<?php
declare(strict_types=1);

if (PHP_SAPI !== 'cli') {
    exit(1);
}

$raw = stream_get_contents(STDIN);
$input = json_decode($raw ?: '', true);
if (!is_array($input)) {
    fwrite(STDERR, "Invalid JSON input\n");
    exit(2);
}

require_once '/www/server/artdon_runtime/new_erp/services/quotation/current/service/bootstrap.php';

use Artdon\Centers\Base\AccessContext;
use Artdon\Centers\Base\Contracts\Quotation\UserPolicy;
use Artdon\Centers\Quotation\QuoteAccess;
use Artdon\Centers\Quotation\QuoteStore;

$db = erp_db();
$mode = (string) ($input['mode'] ?? 'push');

if ($mode === 'poll') {
    $ids = array_values(array_filter(array_map('strval', (array) ($input['ids'] ?? [])), static fn(string $s): bool => (bool) preg_match('/\A[a-f0-9-]{36}\z/i', $s)));
    if (!$ids) {
        echo json_encode(['ok' => true, 'records' => []], JSON_UNESCAPED_UNICODE) . "\n";
        exit(0);
    }
    $ids = array_slice($ids, 0, 50);
    $marks = implode(',', array_fill(0, count($ids), '?'));
    $rows = \erp_query($db, "SELECT id, number, status, version, revision, owner_user_id, content_json, updated_at, deleted_at FROM quote_workflow_records WHERE id IN ($marks)", $ids)->fetchAll(PDO::FETCH_ASSOC);
    $records = [];
    foreach ($rows as $r) {
        $cj = json_decode((string) $r['content_json'], true) ?: [];
        $lines = is_array($cj['lines'] ?? null) ? $cj['lines'] : [];
        $total = 0.0;
        foreach ($lines as $ln) {
            $total += (float) ($ln['qty'] ?? 0) * (float) ($ln['unitPrice'] ?? 0);
        }
        $records[] = [
            'gz_quote_id' => (string) $r['id'],
            'gz_quote_number' => (string) $r['number'],
            'gz_status' => (string) $r['status'],
            'gz_version' => (int) $r['version'],
            'gz_revision' => (int) $r['revision'],
            'deleted' => $r['deleted_at'] !== null,
            'updated_at' => (string) $r['updated_at'],
            'currency' => (string) ($cj['currency'] ?? 'USD'),
            'total' => round($total, 2),
            'paymentTerms' => (string) ($cj['paymentTerms'] ?? ''),
            'tradeTerms' => (string) ($cj['tradeTerms'] ?? ''),
            'deliveryTerms' => (string) ($cj['deliveryTerms'] ?? ''),
            'validUntil' => (string) ($cj['validUntil'] ?? ''),
            'lines' => $lines,
        ];
    }
    echo json_encode(['ok' => true, 'records' => $records], JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES) . "\n";
    exit(0);
}

function resolve_customer(PDO $db, array $in): ?array {
    $cols = "c.id, c.public_id, c.code, c.name, c.name_en, c.country_code, c.address, c.owner_user_id";
    $uuid = trim((string) ($in['gz_customer_uuid'] ?? ''));
    if ($uuid !== '') {
        $c = \erp_query($db, "SELECT $cols FROM customers c WHERE c.public_id=? AND c.deleted_at IS NULL AND c.status='active' LIMIT 1", [$uuid])->fetch(PDO::FETCH_ASSOC);
        if ($c) return $c;
    }
    $keys = array_values(array_unique(array_filter([
        trim((string) ($in['gz_customer_code'] ?? '')),
        in_array(trim((string) ($in['customer'] ?? '')), ['', '待定客户', 'SMOKE_TEST'], true) ? '' : trim((string) $in['customer']),
    ])));
    foreach ($keys as $k) {
        foreach ([
            ["SELECT $cols FROM customers c WHERE c.deleted_at IS NULL AND c.status='active' AND (lower(c.code)=lower(?) OR lower(c.name)=lower(?) OR lower(COALESCE(c.name_en,''))=lower(?)) LIMIT 1", [$k, $k, $k]],
            ["SELECT $cols FROM customer_profiles p JOIN customers c ON c.id=p.customer_id WHERE c.deleted_at IS NULL AND c.status='active' AND (lower(JSON_UNQUOTE(JSON_EXTRACT(p.profile_json,'$.customerCode')))=lower(?) OR lower(JSON_UNQUOTE(JSON_EXTRACT(p.profile_json,'$.erpCode')))=lower(?)) LIMIT 1", [$k, $k]],
            ["SELECT $cols FROM customer_legacy_links l JOIN customers c ON c.id=l.customer_id WHERE c.deleted_at IS NULL AND c.status='active' AND (lower(JSON_UNQUOTE(JSON_EXTRACT(l.snapshot_json,'$.customer.customer_code')))=lower(?) OR lower(COALESCE(l.source_code,''))=lower(?)) LIMIT 1", [$k, $k]],
        ] as [$sql, $params]) {
            try { $c = \erp_query($db, $sql, $params)->fetch(PDO::FETCH_ASSOC); if ($c) return $c; } catch (\PDOException $e) {}
        }
    }
    return null;
}

function candidate_users(PDO $db, int $ownerId): array {
    $out = [];
    $seen = [];
    $rows = \erp_query($db, "SELECT id, username, auth_version, display_name FROM users WHERE status='active' AND (id=? OR lower(username) IN ('sukie','qiulei'))", [$ownerId])->fetchAll(PDO::FETCH_ASSOC);
    $byId = [];
    foreach ($rows as $r) $byId[(int) $r['id']] = $r;
    if (isset($byId[$ownerId])) { $out[] = $byId[$ownerId]; $seen[$ownerId] = true; }
    foreach ($rows as $r) if (strtolower((string) $r['username']) === 'sukie' && !isset($seen[(int) $r['id']])) { $out[] = $r; $seen[(int) $r['id']] = true; }
    foreach ($rows as $r) if (strtolower((string) $r['username']) === 'qiulei' && !isset($seen[(int) $r['id']])) { $out[] = $r; $seen[(int) $r['id']] = true; }
    return $out;
}

function load_profile(PDO $db, string $type, int $legacyId, int $fallbackId): array {
    $r = \erp_query($db, "SELECT legacy_id, name, value_json FROM quotation_document_profiles WHERE profile_type=? AND legacy_id IN (?,?) ORDER BY (legacy_id=?) DESC LIMIT 1", [$type, $legacyId, $fallbackId, $legacyId])->fetch(PDO::FETCH_ASSOC);
    if (!$r) return ['id' => $fallbackId, 'name' => '', 'value' => []];
    return ['id' => (int) $r['legacy_id'], 'name' => (string) $r['name'], 'value' => json_decode((string) $r['value_json'], true) ?: []];
}

function build_bom_rows(PDO $db, string $model): array {
    $b = \erp_query($db, "SELECT sheet_uid, model, name, payload_json FROM bom_cost_sheets WHERE lower(model)=lower(?) ORDER BY updated_at DESC, id DESC LIMIT 1", [$model])->fetch(PDO::FETCH_ASSOC);
    if (!$b) return ['sheetUid' => '', 'baseCostCny' => 0.0, 'rows' => [], 'dims' => '', 'cutout' => '', 'series' => ''];
    $cm = \erp_query($db, "SELECT category, web_series, web_dimensions, dim_opening FROM catalog_models WHERE lower(model_no)=lower(?) LIMIT 1", [$model])->fetch(PDO::FETCH_ASSOC) ?: [];
    $p = json_decode((string) $b['payload_json'], true) ?: [];
    $rows = is_array($p['rows'] ?? null) ? $p['rows'] : [];
    $base = (float) ($p['labor'] ?? 0) + (float) ($p['packaging'] ?? 0);
    foreach ($rows as $r) {
        $q = (float) ($r['qty'] ?? 1);
        $bq = max((float) ($r['baseQty'] ?? 1), 1e-9);
        $lp = (float) ($r['lossPct'] ?? 0);
        $sub = (((float) ($r['price'] ?? 0) + (float) ($r['processing'] ?? 0) + (float) ($r['surfaceCost'] ?? 0) * (float) ($r['surfaceQty'] ?? 1) + (float) ($r['surfaceCost2'] ?? 0)) * $q / $bq) * (1.0 + $lp / 100.0);
        $base += $sub;
    }
    return [
        'sheetUid' => (string) $b['sheet_uid'], 'name' => (string) $b['name'],
        'baseCostCny' => round($base, 4), 'rows' => $rows,
        'dims' => (string) ($cm['web_dimensions'] ?? ''), 'cutout' => (string) ($cm['dim_opening'] ?? ''),
        'series' => (string) ($cm['web_series'] ?? $p['series'] ?? ''),
    ];
}

if ($mode === 'remove') {
    $gzId = (string) ($input['gz_quote_id'] ?? '');
    $cands = candidate_users($db, 11);
    foreach ($cands as $u) {
        try {
            $res = AccessContext::run($db, ['id' => (int) $u['id'], 'auth_version' => (int) $u['auth_version']], static function (array $actor) use ($db, $gzId): array {
                $actor = UserPolicy::attach($db, $actor);
                $row = QuoteStore::row($db, $actor, $gzId, true);
                return QuoteStore::command($db, $actor, ['action' => 'remove', 'id' => $gzId, 'expectedVersion' => (int) $row['version'], 'requestId' => 'aiq_rm_' . substr(str_replace('-', '', $gzId), 0, 24), 'reason' => 'smoke test cleanup'], erp_context());
            }, true);
            echo json_encode(['ok' => true, 'removed' => $res['record']['deleted'] ?? true], JSON_UNESCAPED_UNICODE) . "\n";
            exit(0);
        } catch (Throwable $e) {
            continue;
        }
    }
    echo json_encode(['ok' => false, 'error' => 'Unable to remove'], JSON_UNESCAPED_UNICODE) . "\n";
    exit(0);
}

$cust = resolve_customer($db, $input);
if (!$cust) {
    $cname = (string) ($input['customer'] ?? '未指定客户');
    echo json_encode(['ok' => false, 'status' => 'failed', 'error' => "未在广州 ERP 客户库找到「{$cname}」，请在右侧面板选择已有广州客户（或先将线索推入广州 CRM）"], JSON_UNESCAPED_UNICODE) . "\n";
    exit(0);
}

$qid = (string) ($input['qid'] ?? ('Q-' . date('YmdHis')));
$model = (string) ($input['model'] ?? '');
$qty = max(1, (int) ($input['qty'] ?? 100));
$currency = in_array((string) ($input['currency'] ?? 'USD'), ['CNY', 'USD', 'EUR'], true) ? (string) $input['currency'] : 'USD';
$bd = is_array($input['breakdown_json'] ?? null) ? $input['breakdown_json'] : [];
$netUnit = round((float) ($input['net_unit_price'] ?? ($bd['net_unit_price'] ?? 0)), 2);
$netTotal = round($netUnit * $qty, 2);
$unitPriceStr = number_format($netUnit, 2, '.', '');
$qtyStr = (string) $qty;
$rate = (float) ($bd['rate_cny'] ?? ($currency === 'CNY' ? 1.0 : ($currency === 'EUR' ? 7.8 : 6.5)));
$unitCostCny = round((float) ($bd['unit_cost_cny'] ?? ($input['unit_cost_cny'] ?? 0)), 4);
$unitCostCur = round($unitCostCny / max($rate, 0.0001), 4);
$gmPct = (float) ($bd['gross_margin_pct'] ?? ($input['gross_margin_pct'] ?? 0));

$hdr = load_profile($db, 'header', (int) ($input['header_id'] ?? 1), 1);
$bnk = load_profile($db, 'bank', (int) ($input['bank_id'] ?? 3), 3);
$trm = load_profile($db, 'terms', (int) ($input['terms_id'] ?? 3), 3);
$hdrVal = $hdr['value'];
$bnkVal = $bnk['value'];
$trmRows = json_decode((string) ($trm['value']['terms_json'] ?? '[]'), true) ?: [];

$payDefault = '30% Deposit before production, 70% payment before shipment';
$tradeDefault = 'EXWORK';
$delivDefault = '25-35 Days After Confirmed';
foreach ($trmRows as $tr) {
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
$seller = mb_substr((string) ($hdrVal['company'] ?? 'Artdon Lighting Limited'), 0, 200, 'UTF-8');

$bomData = build_bom_rows($db, $model);
$compInputs = is_array($bd['components'] ?? null) ? $bd['components'] : [];
$wsComps = [];
$specParts = [];
foreach ($compInputs as $ci) {
    $slot = (string) ($ci['slot'] ?? 'extra');
    $replaces = [];
    foreach ($bomData['rows'] as $br) {
        $txt = ($br['name'] ?? '') . ' ' . ($br['spec'] ?? '');
        if ($slot === 'led' && preg_match('/芯片|光源|cob|cree|bridgelux|citizen|osram/i', $txt)) $replaces[] = (string) ($br['id'] ?? '');
        if ($slot === 'driver' && preg_match('/驱动|电源|driver|eaglerise|tridonic|lifud|philips/i', $txt)) $replaces[] = (string) ($br['id'] ?? '');
    }
    $replaces = array_values(array_filter($replaces));
    $wsComps[] = [
        'id' => 'QC-' . substr(md5($qid . ($ci['item_code'] ?? '')), 0, 12),
        'slot' => $slot, 'mode' => $replaces ? 'replace' : 'additional', 'replacesRowIds' => $replaces,
        'materialId' => 'YF-' . $slot . ':' . (string) ($ci['item_code'] ?? ''),
        'code' => (string) ($ci['item_code'] ?? ''), 'name' => (string) ($ci['item_name'] ?? ''),
        'spec' => (string) ($ci['spec'] ?? ''), 'unit' => 'PCS', 'qty' => 1, 'baseQty' => 1, 'lossPct' => 0,
        'unitCost' => (float) ($ci['unit_cost_cny'] ?? 0), 'processing' => 0, 'surfaceCost' => 0, 'surfaceQty' => 1,
        'surface2' => '', 'surfaceCost2' => 0, 'currency' => 'CNY',
        'source' => '易飞标准成本 · AI 工作流带入', 'priceConfirmed' => true, 'reason' => '',
    ];
    $specParts[] = ($ci['label'] ?? $slot) . ': ' . ($ci['item_name'] ?? '');
}
$finish = trim((string) ($input['finish_color'] ?? '')) ?: 'Matt Black';
$specStr = mb_substr(implode(' | ', array_filter(array_merge($specParts, [$finish, $bomData['cutout'] ? 'Cutout ' . $bomData['cutout'] : '', $bomData['dims']]))), 0, 3900, 'UTF-8');

$lineId = 'QL-' . substr(md5($qid), 0, 14);
$record = [
    'number' => '', 'customerId' => (string) $cust['public_id'], 'currency' => $currency,
    'title' => (string) ($input['notes'] ?? ''), 'notes' => (string) ($input['notes'] ?? ''),
    'paymentTerms' => $payTerms, 'tradeTerms' => $tradeTerms, 'deliveryTerms' => $delivTerms,
    'validUntil' => $validUntil, 'quoteDate' => $today, 'seller' => $seller,
    'sourceLocalId' => mb_substr('aiwf_' . $qid, 0, 90, 'UTF-8'),
    'lines' => [[
        'model' => $model, 'name' => (string) ($bomData['name'] ?: $model), 'specification' => $specStr,
        'qty' => $qtyStr, 'unitPrice' => $unitPriceStr,
        'priceSource' => 'BOM + 易飞实时价',
        'priceReason' => mb_substr(($input['customer_level'] ?? 'P3') . ' 倍率 ' . ($bd['multiplier'] ?? '1.6') . ' / 折扣 ' . ($bd['discount_pct'] ?? 0) . '%', 0, 900, 'UTF-8'),
        'delivery' => $delivTerms,
    ]],
];

$workspace = [
    'customerId' => (string) $cust['public_id'], 'contactId' => '', 'projectId' => '', 'projectReference' => '',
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
    'exchangeRateDate' => $today, 'pricingMode' => ($input['pricing_mode'] ?? 'level') === 'margin' ? 'margin' : 'multiplier',
    'multiplier' => (float) ($bd['multiplier'] ?? 1.6), 'marginPct' => (float) ($gmPct ?: 35),
    'validUntil' => $validUntil, 'paymentTerms' => $payTerms, 'tradeTerms' => $tradeTerms, 'deliveryTerms' => $delivTerms,
    'quoteDate' => $today, 'customerDocument' => 'quotation', 'manualSnapshots' => [],
    'lines' => [[
        'id' => $lineId, 'kind' => 'standard', 'type' => 'product', 'model' => $model,
        'name' => (string) ($bomData['name'] ?: $model), 'nameCn' => (string) ($bomData['name'] ?: $model),
        'series' => $bomData['series'], 'specification' => $specStr, 'customerCode' => (string) ($input['customer_code'] ?? ''),
        'dimensions' => $bomData['dims'], 'dimensionData' => ['cutout' => $bomData['cutout']],
        'qty' => $qty, 'unit' => 'PCS', 'costMode' => 'bom',
        'bomRef' => ['sheetUid' => $bomData['sheetUid'], 'model' => $model, 'baseCostCny' => $bomData['baseCostCny'], 'rows' => $bomData['rows']],
        'components' => $wsComps, 'specs' => ['finish' => $finish], 'remarks' => [],
        'humanReviewed' => true, 'costConfirmed' => true, 'pricingMode' => 'multiplier',
        'multiplier' => (float) ($bd['multiplier'] ?? 1.6), 'discountPct' => (float) ($bd['discount_pct'] ?? 0),
    ]],
    'calculation' => [
        'valid' => true, 'currency' => $currency, 'exchangeRate' => $rate, 'quantity' => $qty,
        'subtotal' => $netTotal, 'netTotal' => $netTotal, 'total' => $netTotal,
        'costTotalCny' => round($unitCostCny * $qty, 2), 'grossMarginPct' => $gmPct,
        'lines' => [[
            'id' => $lineId, 'valid' => true, 'qty' => $qty, 'currency' => $currency,
            'bomBaseCostCny' => (float) ($bd['bom_base_cost_cny'] ?? $bomData['baseCostCny']),
            'replacedCostCny' => (float) ($bd['replaced_cost_cny'] ?? 0), 'componentCostCny' => (float) ($bd['components_cost_cny'] ?? 0),
            'unitCostCny' => $unitCostCny, 'unitCost' => $unitCostCur,
            'unitPrice' => (float) ($bd['list_unit_price'] ?? $netUnit), 'discountPct' => (float) ($bd['discount_pct'] ?? 0),
            'netUnitPrice' => $netUnit, 'subtotal' => $netTotal, 'netTotal' => $netTotal, 'grossMarginPct' => $gmPct,
        ]],
    ],
];

$targetAction = (string) ($input['target_action'] ?? 'draft');
$existingGzId = trim((string) ($input['gz_quote_id'] ?? ''));
$cands = candidate_users($db, (int) ($cust['owner_user_id'] ?? 0));
$lastErr = '没有可用广州操作账号';

foreach ($cands as $u) {
    try {
        $out = AccessContext::run($db, ['id' => (int) $u['id'], 'auth_version' => (int) $u['auth_version']], static function (array $actor) use ($db, $u, $cust, $qid, $record, $workspace, $existingGzId, $targetAction): array {
            $actor = UserPolicy::attach($db, $actor);
            QuoteAccess::customer($db, $actor, (string) $cust['public_id']);
            if ($existingGzId === '') {
                QuoteAccess::create($actor);
                $saveReq = substr('aiq_save_' . preg_replace('/[^A-Za-z0-9_-]/', '_', $qid) . '_' . substr(md5($qid), 0, 8), 0, 78);
                $res = QuoteStore::command($db, $actor, [
                    'action' => 'save', 'expectedVersion' => 0, 'requestId' => $saveReq,
                    'record' => $record, 'workspace' => $workspace, 'reason' => 'AI工作流确认后自动推送报价草稿',
                ], erp_context());
                $rec = $res['record'];
            } else {
                $row = QuoteStore::row($db, $actor, $existingGzId, true);
                $rec = QuoteStore::dto($db, $actor, $row);
            }
            $warn = '';
            if ($targetAction === 'submit' && ($rec['status'] ?? '') === 'draft') {
                try {
                    $subReq = substr('aiq_sub_' . preg_replace('/[^A-Za-z0-9_-]/', '_', $qid) . '_v' . $rec['version'], 0, 78);
                    $res2 = QuoteStore::command($db, $actor, [
                        'action' => 'submit', 'id' => $rec['id'], 'expectedVersion' => (int) $rec['version'],
                        'requestId' => $subReq, 'reason' => 'AI工作流发起送审（外发前须经广州审批）',
                    ], erp_context());
                    $rec = $res2['record'];
                } catch (Throwable $se) {
                    $warn = '已生成广州草稿，送审提示：' . $se->getMessage();
                }
            }
            return [
                'ok' => true, 'status' => 'synced', 'gz_quote_id' => (string) $rec['id'],
                'gz_quote_number' => (string) $rec['number'], 'gz_status' => (string) $rec['status'],
                'gz_version' => (int) $rec['version'], 'gz_revision' => (int) $rec['revision'],
                'gz_owner_name' => (string) $u['display_name'], 'error' => $warn,
                'record' => $rec['record'] ?? [], 'calculation' => $rec['calculation'] ?? [],
            ];
        }, true);
        echo json_encode($out, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES) . "\n";
        exit(0);
    } catch (Throwable $e) {
        $lastErr = '[' . $u['username'] . '] ' . $e->getMessage();
    }
}

echo json_encode(['ok' => false, 'status' => 'failed', 'error' => mb_substr($lastErr, 0, 220, 'UTF-8')], JSON_UNESCAPED_UNICODE) . "\n";
