<?php
declare(strict_types=1);

use Artdon\Centers\Quotation\Documents\ComponentSpecification;
use Artdon\Centers\Quotation\QuoteCustomerCode;

require_once __DIR__ . '/gz_quote_bom.php';

function gz_build_components(string $qid, array $bomRows, array $classification, array $compInputs, bool $excludeDriver): array
{
    $rowById = [];
    foreach ($bomRows as $r) {
        if (!empty($r['id'])) $rowById[(string) $r['id']] = $r;
    }
    $excludedBySlot = [];
    foreach ($classification as $cl) {
        if (!empty($cl['excluded']) && isset($rowById[$cl['rowId']])) {
            $excludedBySlot[$cl['slot']][] = $cl['rowId'];
        }
    }
    $claimed = [];
    $wsComps = [];
    $compCostCny = 0.0;

    foreach ($compInputs as $idx => $ci) {
        $slot = in_array((string) ($ci['slot'] ?? ''), ['led', 'connector', 'driver', 'optic', 'extra'], true) ? (string) $ci['slot'] : 'extra';
        $targets = [];
        foreach ($excludedBySlot[$slot] ?? [] as $rid) {
            if (!isset($claimed[$rid])) {
                $targets[] = $rid;
                $claimed[$rid] = true;
            }
        }
        $mode = $targets ? 'replace' : 'additional';
        $code = trim((string) ($ci['item_code'] ?? ''));
        $reason = '';
        if ($mode === 'additional' && $code !== '') {
            foreach ($bomRows as $br) {
                if (strcasecmp(trim((string) ($br['code'] ?? '')), $code) === 0 && !isset($claimed[(string) ($br['id'] ?? '')])) {
                    $reason = 'AI工作流另加选配';
                    break;
                }
            }
        }
        $cost = round(gz_num($ci['unit_cost_cny'] ?? 0, 0.0), 4);
        if ($cost <= 0 && $reason === '') $reason = '易飞待核价';
        $compCostCny += $cost;
        $wsComps[] = [
            'id' => 'QC-' . substr(md5($qid . '|' . $slot . '|' . $code . '|' . $idx), 0, 12),
            'slot' => $slot, 'mode' => $mode, 'replacesRowIds' => $targets,
            'materialId' => 'YF-' . $slot . ':' . $code, 'code' => $code,
            'name' => (string) ($ci['item_name'] ?? ''), 'spec' => (string) ($ci['spec'] ?? ''),
            'unit' => 'PCS', 'qty' => 1, 'baseQty' => 1, 'lossPct' => 0, 'unitCost' => $cost,
            'processing' => 0, 'surfaceCost' => 0, 'surfaceQty' => 1, 'surface2' => '', 'surfaceCost2' => 0,
            'currency' => 'CNY', 'source' => '易飞标准成本 · AI 工作流带入', 'priceConfirmed' => $cost > 0, 'reason' => $reason,
        ];
    }

    foreach ($classification as $cl) {
        if (empty($cl['excluded'])) continue;
        $rid = (string) $cl['rowId'];
        if (isset($claimed[$rid]) || !isset($rowById[$rid])) continue;
        $br = $rowById[$rid];
        $slot = (string) $cl['slot'];
        $qty = gz_num($br['qty'] ?? 1, 1.0);
        $baseQty = max(gz_num($br['baseQty'] ?? 1, 1.0), 1e-9);
        $lossPct = gz_num($br['lossPct'] ?? 0, 0.0);
        $price = gz_num($br['price'] ?? 0, 0.0);
        $proc = gz_num($br['processing'] ?? 0, 0.0);
        $sc = gz_num($br['surfaceCost'] ?? 0, 0.0);
        $sq = gz_num($br['surfaceQty'] ?? 1, 1.0);
        $sc2 = gz_num($br['surfaceCost2'] ?? 0, 0.0);
        $omit = ($slot === 'driver' && $excludeDriver);
        if (!$omit) {
            $compCostCny += round($qty / $baseQty * (1.0 + $lossPct / 100.0) * ($price + $proc + $sc * $sq + $sc2), 6);
        }
        $wsComps[] = [
            'id' => 'QC-' . substr(md5($qid . ($omit ? '|omit|' : '|keep|') . $rid), 0, 12),
            'slot' => $slot, 'mode' => $omit ? 'omitted' : 'replace', 'replacesRowIds' => [$rid],
            'materialId' => 'BOM:' . $rid, 'code' => (string) ($br['code'] ?? ''),
            'name' => (string) ($br['name'] ?? ''), 'spec' => (string) ($br['spec'] ?? ''),
            'unit' => (string) ($br['unit'] ?? 'PCS') ?: 'PCS',
            'qty' => $qty, 'baseQty' => $baseQty, 'lossPct' => $lossPct,
            'unitCost' => $price, 'processing' => $proc, 'surfaceCost' => $sc, 'surfaceQty' => $sq,
            'surface2' => (string) ($br['surface2'] ?? ''), 'surfaceCost2' => $sc2,
            'currency' => 'CNY', 'source' => $omit ? '客户要求不含驱动' : '原 BOM 默认配置',
            'priceConfirmed' => true, 'reason' => $omit ? '客户要求不含驱动' : ($price == 0.0 ? '原BOM零价件' : ''),
        ];
    }
    return ['components' => $wsComps, 'componentCostCny' => round($compCostCny, 6)];
}

function gz_build_quote_payload(PDO $db, array $cust, array $input, array $hdr, array $bnk, array $trm): array
{
    $qid = (string) ($input['qid'] ?? ('Q-' . date('YmdHis')));
    $model = (string) ($input['model'] ?? '');
    $qty = max(1, (int) ($input['qty'] ?? 100));
    $currency = in_array((string) ($input['currency'] ?? 'USD'), ['CNY', 'USD', 'EUR'], true) ? (string) $input['currency'] : 'USD';
    $bd = is_array($input['breakdown_json'] ?? null) ? $input['breakdown_json'] : [];
    $rate = $currency === 'CNY' ? 1.0 : gz_num($bd['rate_cny'] ?? ($currency === 'EUR' ? 7.8 : 6.5), 6.5);

    $bundle = gz_load_product_bundle($db, $model);
    $hasBom = $bundle['record'] !== null && $bundle['calc'] !== null;
    $bomRows = is_array($bundle['record']['rows'] ?? null) ? $bundle['record']['rows'] : [];
    $classification = [];
    $excludedIds = [];
    $excludedCostCny = 0.0;
    if ($hasBom) {
        $calcRowMap = array_column($bundle['calc']['rows'], 'subtotal', 'id');
        foreach ($bomRows as $br) {
            $rid = (string) ($br['id'] ?? '');
            $slot = gz_classify_row($br);
            $exc = gz_core_component($br);
            $classification[] = ['rowId' => $rid, 'code' => (string) ($br['code'] ?? ''), 'name' => (string) ($br['name'] ?? ''), 'slot' => $slot, 'excluded' => $exc];
            if ($exc) { $excludedIds[] = $rid; $excludedCostCny += (float) ($calcRowMap[$rid] ?? 0); }
        }
    }

    $compInputs = is_array($bd['components'] ?? null) ? $bd['components'] : [];
    $excludeDriver = !empty($input['exclude_driver']) || !empty($bd['exclude_driver']);
    $builtComps = gz_build_components($qid, $bomRows, $classification, $compInputs, $excludeDriver);
    $bomBaseCny = $hasBom ? (float) $bundle['calc']['total'] : gz_num($bd['unit_cost_cny'] ?? ($input['unit_cost_cny'] ?? 0), 0.0);
    $unitCostCny = $hasBom ? round(max(0.0, $bomBaseCny - $excludedCostCny + $builtComps['componentCostCny']), 6) : round($bomBaseCny, 6);
    $unitCostCur = round($unitCostCny / max($rate, 0.0001), 6);

    $pmRaw = (string) ($input['pricing_mode'] ?? 'level');
    $linePricingMode = $pmRaw === 'margin' ? 'margin' : ($pmRaw === 'manual' ? 'manual' : 'multiplier');
    $mult = gz_num($bd['multiplier'] ?? 1.6, 1.6);
    $discountPct = gz_num($bd['discount_pct'] ?? 0, 0.0);
    $targetGm = gz_num($bd['gross_margin_pct'] ?? ($input['gross_margin_pct'] ?? 35), 35.0);
    $listUnit = gz_num($bd['list_unit_price'] ?? 0, 0.0);
    $suggested = ($linePricingMode === 'manual' && $listUnit > 0) ? $listUnit
        : ($linePricingMode === 'margin' ? round($unitCostCur / max(0.0001, 1.0 - min(99.99, $targetGm) / 100.0), 6) : round($unitCostCur * $mult, 6));
    $unitPrice = round($suggested, 2);
    $netUnit = round($unitPrice * (1.0 - $discountPct / 100.0), 2);
    $subtotal = round($unitPrice * $qty, 2);
    $netTotal = round($netUnit * $qty, 2);
    $costTotal = round($unitCostCur * $qty, 6);
    $costTotalCny = round($unitCostCny * $qty, 6);
    $grossProfit = round($netTotal - $costTotal, 2);
    $gmPct = $netTotal > 0 ? round($grossProfit / $netTotal * 100.0, 2) : 0.0;

    $specs = gz_auto_specs($bomRows);
    foreach ($compInputs as $ci) {
        foreach (gz_parse_accessory_specs((string) ($ci['slot'] ?? 'extra'), ['name' => $ci['item_name'] ?? '', 'spec' => $ci['spec'] ?? '']) as $k => $v) {
            if ($v !== '') $specs[$k] = $v;
        }
    }
    if ($specs['power'] === '' && $bundle['catalogPower'] !== '') $specs['power'] = $bundle['catalogPower'];
    if ($specs['beam'] === '' && $bundle['catalogBeam'] !== '') $specs['beam'] = $bundle['catalogBeam'];
    if ($bundle['cutoutText'] !== '') $specs['cutout'] = $bundle['cutoutText'];
    $specs['finish'] = trim((string) ($input['finish_color'] ?? '')) ?: ($specs['finish'] ?: 'Matt Black');

    $payDefault = '30% Deposit before production, 70% payment before shipment';
    $tradeDefault = 'EXWORK';
    $delivDefault = '25-35 Days After Confirmed';
    foreach (json_decode((string) ($trm['value']['terms_json'] ?? '[]'), true) ?: [] as $tr) {
        $k = strtolower((string) ($tr[0] ?? ''));
        $v = trim((string) ($tr[1] ?? ''));
        if ($v !== '' && $v !== '/') {
            if (str_contains($k, 'payment')) $payDefault = $v;
            elseif (str_contains($k, 'price terms')) $tradeDefault = $v;
            elseif (str_contains($k, 'delivery')) $delivDefault = $v;
        }
    }
    $today = (new DateTimeImmutable('now', new DateTimeZone('Asia/Shanghai')))->format('Y-m-d');
    $validUntil = trim((string) ($input['valid_until'] ?? '')) ?: (new DateTimeImmutable('+15 days', new DateTimeZone('Asia/Shanghai')))->format('Y-m-d');
    $payTerms = trim((string) ($input['payment_terms'] ?? '')) ?: $payDefault;
    $tradeTerms = trim((string) ($input['trade_terms'] ?? '')) ?: $tradeDefault;
    $delivTerms = trim((string) ($input['delivery_terms'] ?? '')) ?: $delivDefault;
    $hdrVal = $hdr['value'];
    $bnkVal = $bnk['value'];
    $seller = mb_substr((string) ($hdrVal['company'] ?? 'Artdon Lighting Limited'), 0, 200, 'UTF-8');

    $recSpec = [$bundle['nameEn']];
    foreach ($compInputs as $ci) {
        $rawC = trim(($ci['item_name'] ?? '') . ' · ' . ($ci['spec'] ?? ''));
        if (($ci['slot'] ?? '') === 'led' && class_exists(ComponentSpecification::class)) $recSpec[] = 'LED: ' . ComponentSpecification::led($rawC);
        elseif (($ci['slot'] ?? '') === 'driver' && class_exists(ComponentSpecification::class)) $recSpec[] = 'LED Driver: ' . ComponentSpecification::driver($rawC);
    }
    $custCodes = class_exists(QuoteCustomerCode::class) ? QuoteCustomerCode::map($db, [(int) $cust['id']]) : [];
    $custCode = $custCodes[(int) $cust['id']] ?? (string) ($cust['code'] ?? '');
    $lineId = 'QL-' . substr(md5($qid), 0, 14);
    $nowIso = gmdate('Y-m-d\TH:i:s\Z');

    $line = [
        'id' => $lineId, 'kind' => 'standard', 'type' => 'product', 'model' => $model,
        'name' => $bundle['nameEn'], 'nameCn' => $bundle['nameCn'], 'nameEn' => $bundle['nameEn'],
        'description' => '', 'series' => $bundle['series'], 'category' => $bundle['category'],
        'installation' => '', 'specification' => '', 'customerCode' => (string) ($input['customer_code'] ?? ''),
        'dimensions' => $bundle['dimensions'], 'dimensionData' => $bundle['dimensionData'], 'shape' => $bundle['shape'],
        'moq' => 100, 'namingId' => $bundle['namingId'],
        'productMedia' => $bundle['productMedia'], 'drawingMedia' => $bundle['drawingMedia'], 'image' => '', 'drawingImage' => '',
        'qty' => $qty, 'unit' => 'PCS', 'costMode' => $hasBom ? 'body' : 'manual',
        'bomRef' => $hasBom ? [
            'bomId' => $bundle['bomId'], 'model' => $model, 'version' => (string) $bundle['record']['version'],
            'revision' => $bundle['revision'], 'snapshotId' => '', 'stage' => (string) $bundle['record']['stage'],
            'kind' => '已保存成本单', 'currency' => 'CNY', 'capturedAt' => $nowIso,
            'record' => $bundle['record'], 'calculation' => $bundle['calc'],
            'excludedRowIds' => $excludedIds, 'classification' => $classification,
        ] : null,
        'manualCostCny' => $hasBom ? null : $unitCostCny, 'manualCostReason' => $hasBom ? '' : '无BOM兜底成本',
        'components' => $builtComps['components'], 'specs' => $specs, 'remarks' => ['', '', '', ''],
        'humanReviewed' => true, 'costConfirmed' => true, 'extraLabor' => 0, 'extraPackaging' => 0,
        'pricingMode' => $linePricingMode, 'multiplier' => $mult, 'marginPct' => $targetGm,
        'manualUnitPrice' => $linePricingMode === 'manual' ? $unitPrice : null,
        'manualReason' => $linePricingMode === 'manual' ? 'AI工作流指定单价' : '',
        'discountPct' => $discountPct, 'commissionable' => true, 'customerNote' => (string) ($input['notes'] ?? ''),
    ];

    $calcLine = [
        'id' => $lineId, 'valid' => true, 'issues' => [], 'qty' => $qty, 'currency' => $currency,
        'bomBaseCostCny' => round($bomBaseCny, 6), 'excludedCostCny' => round($excludedCostCny, 6),
        'replacedCostCny' => 0, 'componentCostCny' => round($builtComps['componentCostCny'], 6),
        'unitCostCny' => $unitCostCny, 'unitCost' => $unitCostCur, 'suggestedUnitPrice' => $suggested,
        'unitPrice' => $unitPrice, 'discountPct' => $discountPct, 'netUnitPrice' => $netUnit,
        'subtotal' => $subtotal, 'discountAmount' => round($subtotal - $netTotal, 2), 'netTotal' => $netTotal,
        'taxAmount' => 0, 'costTotalCny' => $costTotalCny, 'costTotal' => $costTotal,
        'grossProfit' => $grossProfit, 'grossMarginPct' => $gmPct, 'commissionBase' => $netTotal,
    ];

    return [
        'record' => [
            'number' => '', 'customerId' => (string) $cust['public_id'], 'currency' => $currency,
            'title' => (string) ($input['notes'] ?? ''), 'notes' => (string) ($input['notes'] ?? ''),
            'paymentTerms' => $payTerms, 'tradeTerms' => $tradeTerms, 'deliveryTerms' => $delivTerms,
            'validUntil' => $validUntil, 'quoteDate' => $today, 'seller' => $seller,
            'sourceLocalId' => mb_substr('aiwf_' . $qid, 0, 90, 'UTF-8'),
            'lines' => [[
                'model' => $model, 'name' => $bundle['nameEn'],
                'specification' => mb_substr(implode(' | ', array_filter($recSpec)), 0, 3900, 'UTF-8'),
                'qty' => (string) $qty, 'unitPrice' => number_format($netUnit, 2, '.', ''),
                'priceSource' => $hasBom ? 'BOM 成本' : '人工核价',
                'priceReason' => mb_substr('成本倍率 ' . $mult . ($discountPct > 0 ? ' / 折扣 ' . $discountPct . '%' : ''), 0, 900, 'UTF-8'),
                'delivery' => $delivTerms,
            ] + ($bundle['namingId'] !== '' ? ['modelId' => $bundle['namingId']] : [])],
        ],
        'workspace' => [
            'customerId' => (string) $cust['public_id'], 'contactId' => '', 'projectId' => '', 'projectReference' => '',
            'customerSnapshot' => [
                'id' => (string) $cust['public_id'], 'code' => $custCode, 'customerCode' => $custCode,
                'name' => (string) ($cust['name'] ?? ''), 'nameEn' => (string) ($cust['name_en'] ?? ''),
                'address' => (string) ($cust['address'] ?? ''),
            ],
            'companyId' => 'legacy-header-' . $hdr['id'], 'accountId' => 'legacy-bank-' . $bnk['id'],
            'companySnapshot' => [
                'id' => 'legacy-header-' . $hdr['id'], 'name' => (string) ($hdrVal['name'] ?? $hdr['name']),
                'nameEn' => $seller, 'fromText' => (string) ($hdrVal['from_text'] ?? ''),
                'headerText' => (string) ($hdrVal['stamp'] ?? ''), 'active' => true, 'legacyHeaderId' => $hdr['id'],
            ],
            'accountSnapshot' => [
                'id' => 'legacy-bank-' . $bnk['id'], 'companyId' => 'legacy-header-' . $hdr['id'],
                'name' => (string) ($bnkVal['name'] ?? $bnk['name']), 'rawText' => (string) ($bnkVal['text'] ?? ''),
                'extraTerms' => (string) ($bnkVal['extra_terms'] ?? ''), 'configured' => true, 'active' => true, 'legacyBankId' => $bnk['id'],
            ],
            'quotationTerms' => (string) ($bnkVal['extra_terms'] ?? ''),
            'currency' => $currency, 'pricePrecision' => 2, 'exchangeRate' => $rate, 'exchangeRateSource' => '统一汇率',
            'exchangeRateDate' => $today, 'pricingMode' => $linePricingMode,
            'multiplier' => $mult, 'marginPct' => $targetGm, 'taxPct' => 0, 'commissionPct' => 0,
            'validUntil' => $validUntil, 'paymentTerms' => $payTerms, 'tradeTerms' => $tradeTerms, 'deliveryTerms' => $delivTerms,
            'quoteDate' => $today, 'customerDocument' => 'quotation', 'manualSnapshots' => [],
            'lines' => [$line],
            'calculation' => [
                'valid' => true, 'issues' => [], 'currency' => $currency, 'exchangeRate' => $rate,
                'quantity' => $qty, 'shippableQty' => $qty, 'subtotal' => $subtotal,
                'discountAmount' => round($subtotal - $netTotal, 2), 'netTotal' => $netTotal,
                'taxAmount' => 0, 'total' => $netTotal, 'costTotalCny' => $costTotalCny,
                'costTotal' => $costTotal, 'grossProfit' => $grossProfit, 'grossMarginPct' => $gmPct,
                'commissionAmount' => 0, 'commissionBase' => $netTotal, 'lines' => [$calcLine],
            ],
        ],
    ];
}
