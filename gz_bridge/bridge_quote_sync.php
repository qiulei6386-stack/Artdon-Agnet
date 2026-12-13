<?php
declare(strict_types=1);

/**
 * Guangzhou ERP Stage 5 idempotent quotation writeback & live verification handlers.
 */

use Artdon\Centers\Base\Contracts\Quotation\UserPolicy;
use Artdon\Centers\Quotation\QuoteAccess;
use Artdon\Centers\Quotation\QuoteStore;

function bridge_load_quote_profile(PDO $db, string $type, int $legacyId, int $fallbackId): array
{
    $r = \erp_query(
        $db,
        'SELECT legacy_id, name, value_json FROM quotation_document_profiles WHERE profile_type=? AND legacy_id IN (?,?) ORDER BY (legacy_id=?) DESC LIMIT 1',
        [$type, $legacyId, $fallbackId, $legacyId]
    )->fetch(PDO::FETCH_ASSOC);
    if (!$r) {
        return ['id' => $fallbackId, 'name' => '', 'value' => []];
    }
    return ['id' => (int) $r['legacy_id'], 'name' => (string) $r['name'], 'value' => json_decode((string) $r['value_json'], true) ?: []];
}

function bridge_resolve_quote_customer(PDO $db, array $body): ?array
{
    $cols = 'id, public_id, code, name, name_en, country_code, address, owner_user_id';
    $cid = (int) ($body['customer_id'] ?? 0);
    if ($cid > 0) {
        $r = \erp_query($db, "SELECT {$cols} FROM customers WHERE id=? AND deleted_at IS NULL AND status='active' LIMIT 1", [$cid])->fetch(PDO::FETCH_ASSOC);
        if ($r) {
            return $r;
        }
    }
    $code = trim((string) ($body['customer_code'] ?? ''));
    $name = trim((string) ($body['customer_name'] ?? ''));
    foreach (array_values(array_unique(array_filter([$code, $name]))) as $key) {
        $r = \erp_query(
            $db,
            "SELECT {$cols} FROM customers WHERE deleted_at IS NULL AND status='active'
             AND (lower(code)=lower(?) OR lower(name)=lower(?) OR lower(COALESCE(name_en,''))=lower(?)) LIMIT 1",
            [$key, $key, $key]
        )->fetch(PDO::FETCH_ASSOC);
        if ($r) {
            return $r;
        }
    }
    return null;
}

function bridge_quote_sync_push(PDO $db, array $actor, array $body): array
{
    $actor = UserPolicy::attach($db, $actor);
    $idemKey = trim((string) ($body['idempotency_key'] ?? ''));
    $qNum = trim((string) ($body['quote_number'] ?? ''));
    if (strlen($idemKey) < 8 || strlen($idemKey) > 80 || $qNum === '') {
        throw new \ErpInputError('缺少幂等键 idempotency_key 或报价编号 quote_number。', 422);
    }

    $existing = \erp_query(
        $db,
        "SELECT id, number, status, version, revision FROM quote_workflow_records
         WHERE deleted_at IS NULL AND (number = ? OR JSON_UNQUOTE(JSON_EXTRACT(content_json, '$.sourceLocalId')) = ?)
         ORDER BY updated_at DESC LIMIT 1",
        [$qNum, $idemKey]
    )->fetch(PDO::FETCH_ASSOC);

    if ($existing) {
        return [
            'ok' => true,
            'idempotent_replay' => true,
            'gz_quote_id' => (string) $existing['id'],
            'gz_quote_number' => (string) $existing['number'],
            'gz_status' => (string) $existing['status'],
            'gz_version' => (int) $existing['version'],
            'gz_revision' => (int) $existing['revision'],
            'synced_at' => gmdate('c'),
        ];
    }

    $cust = bridge_resolve_quote_customer($db, $body);
    if (!$cust) {
        throw new \ErpInputError('未在广州 CRM 找到对应正式客户档案，请先完成客户匹配或建档。', 422);
    }

    QuoteAccess::customer($db, $actor, (string) $cust['public_id']);
    QuoteAccess::create($actor);

    $hdr = bridge_load_quote_profile($db, 'header', (int) ($body['header_id'] ?? 1), 1);
    $bnk = bridge_load_quote_profile($db, 'bank', (int) ($body['bank_id'] ?? 3), 3);
    $trm = bridge_load_quote_profile($db, 'terms', (int) ($body['terms_id'] ?? 3), 3);
    $hdrVal = $hdr['value'];
    $bnkVal = $bnk['value'];

    $tz = new \DateTimeZone('Asia/Shanghai');
    $today = (new \DateTimeImmutable('now', $tz))->format('Y-m-d');
    $validUntil = trim((string) ($body['valid_until'] ?? '')) ?: (new \DateTimeImmutable('+15 days', $tz))->format('Y-m-d');
    $currency = in_array(strtoupper((string) ($body['currency'] ?? 'USD')), ['USD', 'EUR', 'CNY'], true)
        ? strtoupper((string) $body['currency']) : 'USD';
    $fxRate = max(0.01, (float) ($body['fx_rate'] ?? 6.5));
    $payTerms = trim((string) ($body['payment_terms'] ?? '')) ?: '30% Deposit, 70% Balance before shipment';
    $tradeTerms = trim((string) ($body['trade_terms'] ?? '')) ?: 'EXWORK';
    $delivTerms = trim((string) ($body['delivery_terms'] ?? '')) ?: '25-35 Days After Confirmed';
    $seller = mb_substr((string) ($hdrVal['company'] ?? 'Artdon Lighting Limited'), 0, 200, 'UTF-8');

    $recLines = [];
    $wsLines = [];
    $calcLines = [];
    $subtotal = 0.0;
    $netTotal = 0.0;
    $costTotalCny = 0.0;
    $costTotalQuote = 0.0;
    $totalQty = 0;

    foreach ((array) ($body['lines'] ?? []) as $idx => $ln) {
        if (!is_array($ln)) {
            continue;
        }
        $qty = max(1, (int) ($ln['qty'] ?? 1));
        $netUp = round((float) ($ln['net_unit_price'] ?? 0), 2);
        $listUp = round((float) ($ln['list_unit_price'] ?? $netUp), 2);
        $discPct = round((float) ($ln['discount_pct'] ?? 0), 2);
        $unitCostCny = round((float) ($ln['unit_cost_cny'] ?? 0), 4);
        $unitCostQuote = round($unitCostCny / $fxRate, 4);
        $lineTot = round($netUp * $qty, 2);
        $lineSub = round($listUp * $qty, 2);
        $lineCostCny = round($unitCostCny * $qty, 4);
        $lineCostQ = round($unitCostQuote * $qty, 4);

        $subtotal += $lineSub;
        $netTotal += $lineTot;
        $costTotalCny += $lineCostCny;
        $costTotalQuote += $lineCostQ;
        $totalQty += $qty;

        $tempId = trim((string) ($ln['temp_product_id'] ?? '')) ?: ('TMP-' . ($idx + 1));
        $specTxt = trim((string) ($ln['customer_description'] ?? ''));
        $recLines[] = [
            'model' => $tempId,
            'name' => mb_substr((string) ($ln['product_name'] ?? $tempId), 0, 120, 'UTF-8'),
            'specification' => mb_substr($specTxt !== '' ? $specTxt : $tempId, 0, 3900, 'UTF-8'),
            'qty' => (string) $qty,
            'unitPrice' => number_format($netUp, 2, '.', ''),
            'priceSource' => '日本AI工作流·第三方外采核价',
            'priceReason' => mb_substr("倍率 {$ln['markup_ratio']}x / 折扣 {$discPct}% / 原款 " . ($ln['supplier_model'] ?? ''), 0, 900, 'UTF-8'),
            'delivery' => $delivTerms,
        ];

        $lid = 'QL-' . substr(md5($idemKey . '|' . $idx), 0, 14);
        $wsLines[] = [
            'id' => $lid, 'kind' => 'third_party', 'type' => 'product',
            'model' => $tempId, 'name' => (string) ($ln['product_name'] ?? $tempId),
            'specification' => $specTxt, 'qty' => $qty, 'unit' => 'PCS',
            'costMode' => 'manual', 'bomRef' => null, 'manualCostCny' => $unitCostCny,
            'manualCostReason' => '第三方外采产品（日本AI工作流回传）',
            'pricingMode' => (string) ($body['pricing_mode'] ?? 'level'),
            'multiplier' => (float) ($body['multiplier'] ?? 1.8),
            'discountPct' => $discPct, 'humanReviewed' => true, 'costConfirmed' => true,
            'sourceSnapshot' => ['source_title' => $ln['source_title'] ?? '', 'source_location' => $ln['source_location'] ?? '', 'supplier_code' => $ln['supplier_code'] ?? ''],
        ];
        $calcLines[] = [
            'id' => $lid, 'valid' => true, 'qty' => $qty, 'currency' => $currency,
            'unitCostCny' => $unitCostCny, 'unitCost' => $unitCostQuote,
            'unitPrice' => $listUp, 'discountPct' => $discPct, 'netUnitPrice' => $netUp,
            'netTotal' => $lineTot, 'costTotalCny' => $lineCostCny, 'costTotal' => $lineCostQ,
            'grossMarginPct' => (float) ($ln['gross_margin_pct'] ?? 0),
        ];
    }

    if (!$recLines) {
        throw new \ErpInputError('报价单明细不能为空。', 422);
    }

    $grossProfit = round($netTotal - $costTotalQuote, 2);
    $gmPct = $netTotal > 0 ? round($grossProfit / $netTotal * 100.0, 2) : 0.0;
    $feeNotes = [];
    foreach (['packaging_fee' => 'Packaging', 'freight_fee' => 'Freight', 'other_fee' => 'Other'] as $fk => $lbl) {
        if ((float) ($body[$fk] ?? 0) > 0) {
            $feeNotes[] = "{$lbl}: {$currency} " . number_format((float) $body[$fk], 2, '.', '');
        }
    }
    $notes = trim((string) ($body['notes'] ?? '') . ($feeNotes ? ' | Extra Fees: ' . implode(', ', $feeNotes) : ''));

    $record = [
        'number' => $qNum,
        'customerId' => (string) $cust['public_id'],
        'currency' => $currency,
        'title' => mb_substr((string) ($body['title'] ?? "AI Quotation {$qNum}"), 0, 200, 'UTF-8'),
        'notes' => mb_substr($notes, 0, 1500, 'UTF-8'),
        'paymentTerms' => $payTerms,
        'tradeTerms' => $tradeTerms,
        'deliveryTerms' => $delivTerms,
        'validUntil' => $validUntil,
        'seller' => $seller,
        'sourceLocalId' => mb_substr($idemKey, 0, 90, 'UTF-8'),
        'lines' => $recLines,
    ];

    $workspace = [
        'customerId' => (string) $cust['public_id'],
        'companyId' => 'legacy-header-' . $hdr['id'],
        'accountId' => 'legacy-bank-' . $bnk['id'],
        'currency' => $currency,
        'exchangeRate' => $fxRate,
        'exchangeRateSource' => '广州桥接实时汇率 v' . (int) ($body['fx_version'] ?? 1),
        'exchangeRateDate' => $today,
        'pricingMode' => (string) ($body['pricing_mode'] ?? 'level'),
        'multiplier' => (float) ($body['multiplier'] ?? 1.8),
        'validUntil' => $validUntil,
        'paymentTerms' => $payTerms,
        'tradeTerms' => $tradeTerms,
        'deliveryTerms' => $delivTerms,
        'quoteDate' => $today,
        'lines' => $wsLines,
        'calculation' => [
            'valid' => true, 'currency' => $currency, 'exchangeRate' => $fxRate, 'quantity' => $totalQty,
            'subtotal' => round($subtotal, 2), 'netTotal' => round($netTotal, 2), 'total' => round($netTotal, 2),
            'costTotalCny' => round($costTotalCny, 4), 'costTotal' => round($costTotalQuote, 4),
            'grossProfit' => $grossProfit, 'grossMarginPct' => $gmPct, 'lines' => $calcLines,
        ],
        'aiWorkflowSnapshot' => $body['snapshot'] ?? [],
    ];

    $reqId = substr('aiwf_' . preg_replace('/[^A-Za-z0-9_-]/', '_', $idemKey), 0, 76);
    $res = QuoteStore::command($db, $actor, [
        'action' => 'save', 'expectedVersion' => 0, 'requestId' => $reqId,
        'record' => $record, 'workspace' => $workspace,
        'reason' => "日本AI工作流审核通过回传 ({$qNum})",
    ], erp_context());
    $rec = $res['record'];

    $submitNote = '';
    if (($body['target_action'] ?? '') === 'submit' && ($rec['status'] ?? '') === 'draft') {
        try {
            $sub = QuoteStore::command($db, $actor, [
                'action' => 'submit', 'id' => $rec['id'], 'expectedVersion' => (int) $rec['version'],
                'requestId' => substr('aiwf_sub_' . preg_replace('/[^A-Za-z0-9_-]/', '_', $idemKey), 0, 76),
                'reason' => '日本AI工作流审核后送审留档',
            ], erp_context());
            $rec = $sub['record'];
        } catch (\Throwable $e) {
            $submitNote = $e->getMessage();
        }
    }

    return [
        'ok' => true,
        'idempotent_replay' => false,
        'gz_quote_id' => (string) $rec['id'],
        'gz_quote_number' => (string) $rec['number'],
        'gz_status' => (string) $rec['status'],
        'gz_version' => (int) $rec['version'],
        'gz_revision' => (int) $rec['revision'],
        'submit_note' => $submitNote,
        'synced_at' => gmdate('c'),
    ];
}

function bridge_quote_sync_status(PDO $db, array $actor, string $gzIdOrNumber): array
{
    $key = trim($gzIdOrNumber);
    if ($key === '') {
        throw new \ErpInputError('缺少广州报价 ID 或编号', 422);
    }
    $r = \erp_query(
        $db,
        "SELECT id, number, status, version, revision, content_json, updated_at
         FROM quote_workflow_records
         WHERE deleted_at IS NULL AND (id = ? OR number = ?) LIMIT 1",
        [$key, $key]
    )->fetch(PDO::FETCH_ASSOC);

    if (!$r) {
        return ['exists' => false, 'gz_quote_id' => $key];
    }
    $cj = json_decode((string) ($r['content_json'] ?? '{}'), true) ?: [];
    $lines = is_array($cj['lines'] ?? null) ? $cj['lines'] : [];
    $total = 0.0;
    foreach ($lines as $ln) {
        $total += (float) ($ln['qty'] ?? 0) * (float) ($ln['unitPrice'] ?? 0);
    }
    return [
        'exists' => true,
        'gz_quote_id' => (string) $r['id'],
        'gz_quote_number' => (string) $r['number'],
        'gz_status' => (string) $r['status'],
        'gz_version' => (int) $r['version'],
        'gz_revision' => (int) $r['revision'],
        'currency' => (string) ($cj['currency'] ?? 'USD'),
        'total' => round($total, 2),
        'line_count' => count($lines),
        'updated_at' => (string) $r['updated_at'],
    ];
}
