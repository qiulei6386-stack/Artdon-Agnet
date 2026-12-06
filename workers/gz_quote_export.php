<?php
declare(strict_types=1);

if (PHP_SAPI !== 'cli') {
    exit(1);
}

require_once '/www/server/artdon_runtime/new_erp/services/quotation/current/service/bootstrap.php';

$yBase = '/www/server/artdon_runtime/new_erp/backends/yifei';
$actRaw = @file_get_contents($yBase . '/active.json');
$act = json_decode($actRaw ?: '{}', true);
$build = (string) ($act['build'] ?? '');
if ($build === '' || !is_file("$yBase/$build/centers/yifei/LegacyCatalog.php")) {
    fwrite(STDERR, "Active yifei build not found\n");
    exit(2);
}
require_once "$yBase/$build/centers/yifei/LegacyCatalog.php";

$db = erp_db();
$mdb = \Artdon\Centers\Yifei\LegacyCatalog::db();

$fxRow = $db->query('SELECT usd_rate, eur_rate, version, updated_at FROM quote_exchange_rates ORDER BY id ASC LIMIT 1')->fetch(PDO::FETCH_ASSOC) ?: [];
$fx = [
    'usd_rate' => (float) ($fxRow['usd_rate'] ?? 6.5),
    'eur_rate' => (float) ($fxRow['eur_rate'] ?? 7.8),
    'version' => (int) ($fxRow['version'] ?? 1),
    'updated_at' => (string) ($fxRow['updated_at'] ?? ''),
];

$tplRow = $db->query('SELECT name, content_json FROM quote_price_templates WHERE deleted_at IS NULL ORDER BY updated_at DESC LIMIT 1')->fetch(PDO::FETCH_ASSOC);
$policy = $tplRow ? (json_decode((string) $tplRow['content_json'], true) ?: []) : [];
$policy['name'] = (string) ($tplRow['name'] ?? '默认阶梯策略');

$stdRows = $db->query("SELECT id, name, power_range, installation, dimming_tag, state, content_json FROM quote_standard_configs WHERE deleted_at IS NULL AND state='active'")->fetchAll(PDO::FETCH_ASSOC);
$stdConfigs = [];
foreach ($stdRows as $r) {
    $c = json_decode((string) $r['content_json'], true) ?: [];
    $stdConfigs[] = [
        'id' => (string) $r['id'],
        'name' => (string) $r['name'],
        'power_range' => (string) ($r['power_range'] ?? ''),
        'installation' => (string) ($r['installation'] ?? ''),
        'dimming_tag' => (string) ($r['dimming_tag'] ?? ''),
        'components' => $c['components'] ?? [],
        'specs' => $c['specs'] ?? [],
        'series' => (string) ($c['series'] ?? ''),
    ];
}

$models = [];
$mStmt = $db->query('SELECT model_no, category, product_name, web_series, web_dimensions, dim_opening, dim_outer_d, dim_height, web_image_url, web_drawing_url, image_path FROM catalog_models');
foreach ($mStmt->fetchAll(PDO::FETCH_ASSOC) as $m) {
    $models[(string) $m['model_no']] = $m;
}

$boms = [];
$bStmt = $db->query('SELECT sheet_uid, model, name, stage, payload_json, updated_at FROM bom_cost_sheets ORDER BY updated_at DESC, id DESC');
foreach ($bStmt->fetchAll(PDO::FETCH_ASSOC) as $b) {
    $p = json_decode((string) $b['payload_json'], true) ?: [];
    $rawRows = is_array($p['rows'] ?? null) ? $p['rows'] : [];
    $rows = [];
    $baseCost = 0.0;
    foreach ($rawRows as $row) {
        $qty = (float) ($row['qty'] ?? 1);
        $baseQty = max((float) ($row['baseQty'] ?? 1), 1e-9);
        $lossPct = (float) ($row['lossPct'] ?? 0);
        $price = (float) ($row['price'] ?? 0);
        $proc = (float) ($row['processing'] ?? 0);
        $sc1 = (float) ($row['surfaceCost'] ?? 0);
        $sq1 = (float) ($row['surfaceQty'] ?? 1);
        $sc2 = (float) ($row['surfaceCost2'] ?? 0);
        $sub = (($price + $proc + $sc1 * $sq1 + $sc2) * $qty / $baseQty) * (1.0 + $lossPct / 100.0);
        $baseCost += $sub;
        $rows[] = [
            'id' => (string) ($row['id'] ?? ''),
            'code' => (string) ($row['code'] ?? ''),
            'name' => (string) ($row['name'] ?? ''),
            'spec' => (string) ($row['spec'] ?? ''),
            'category' => (string) ($row['category'] ?? ''),
            'qty' => $qty,
            'baseQty' => $baseQty,
            'lossPct' => $lossPct,
            'price' => $price,
            'processing' => $proc,
            'surfaceCost' => $sc1,
            'surfaceQty' => $sq1,
            'surfaceCost2' => $sc2,
            'unit' => (string) ($row['unit'] ?? ''),
            'subtotal' => round($sub, 4),
        ];
    }
    $cm = $models[(string) $b['model']] ?? [];
    $boms[] = [
        'sheet_uid' => (string) $b['sheet_uid'],
        'model' => (string) $b['model'],
        'name' => (string) $b['name'],
        'stage' => (string) $b['stage'],
        'category' => (string) ($cm['category'] ?? ''),
        'series' => (string) ($cm['web_series'] ?? $p['series'] ?? ''),
        'dimensions' => (string) ($cm['web_dimensions'] ?? ''),
        'cutout' => (string) ($cm['dim_opening'] ?? ''),
        'image_url' => (string) ($cm['web_image_url'] ?? $cm['image_path'] ?? ''),
        'drawing_url' => (string) ($cm['web_drawing_url'] ?? ''),
        'notes' => (string) ($p['notes'] ?? ''),
        'labor_cny' => (float) ($p['labor'] ?? 0),
        'packaging_cny' => (float) ($p['packaging'] ?? 0),
        'base_cost_cny' => round($baseCost + (float) ($p['labor'] ?? 0) + (float) ($p['packaging'] ?? 0), 4),
        'rows' => $rows,
        'updated_at' => (string) ($b['updated_at'] ?? ''),
    ];
}

$slotMap = ['A5-1-' => 'led', 'A5-2-' => 'driver', 'A5-3-' => 'optic', 'A6-4-' => 'connector'];
$components = [];
$cStmt = $mdb->query("SELECT item_code, item_name, spec, std_material, latest_purchase, synced_at FROM yf_invmb WHERE item_code LIKE 'A5-1-%' OR item_code LIKE 'A5-2-%' OR item_code LIKE 'A5-3-%' OR item_code LIKE 'A6-4-%' ORDER BY item_code ASC");
foreach ($cStmt->fetchAll(PDO::FETCH_ASSOC) as $c) {
    $code = (string) $c['item_code'];
    $slot = $slotMap[substr($code, 0, 5)] ?? 'extra';
    $stdMat = (float) ($c['std_material'] ?? 0);
    $latest = $c['latest_purchase'] !== null ? (float) $c['latest_purchase'] : 0.0;
    $cost = $stdMat > 0 ? $stdMat : ($latest > 0 ? $latest : null);
    $components[] = [
        'item_code' => $code,
        'slot' => $slot,
        'item_name' => (string) ($c['item_name'] ?? ''),
        'spec' => (string) ($c['spec'] ?? ''),
        'std_material' => $stdMat > 0 ? round($stdMat, 4) : null,
        'latest_purchase' => $latest > 0 ? round($latest, 4) : null,
        'unit_cost_cny' => $cost !== null ? round($cost, 4) : null,
        'synced_at' => (string) ($c['synced_at'] ?? ''),
    ];
}

$docProfiles = ['headers' => [], 'banks' => [], 'terms' => []];
$pStmt = $db->query('SELECT profile_type, legacy_id, name, value_json FROM quotation_document_profiles ORDER BY profile_type ASC, legacy_id ASC');
foreach ($pStmt->fetchAll(PDO::FETCH_ASSOC) as $pr) {
    $val = json_decode((string) $pr['value_json'], true) ?: [];
    $pt = (string) $pr['profile_type'];
    if ($pt === 'header') {
        $docProfiles['headers'][] = ['id' => (int) $pr['legacy_id'], 'name' => (string) $pr['name'], 'value' => $val];
    } elseif ($pt === 'bank') {
        $docProfiles['banks'][] = ['id' => (int) $pr['legacy_id'], 'name' => (string) $pr['name'], 'value' => $val];
    } elseif ($pt === 'terms') {
        $docProfiles['terms'][] = ['id' => (int) $pr['legacy_id'], 'name' => (string) $pr['name'], 'value' => $val];
    }
}

require_once '/www/server/artdon_runtime/new_erp/services/quotation/current/code/centers/quotation/QuoteCustomerCode.php';
$customers = [];
$custRows = $db->query("SELECT id, public_id, code, name, name_en, country_code, address, owner_user_id FROM customers WHERE deleted_at IS NULL AND status='active' ORDER BY updated_at DESC LIMIT 2000")->fetchAll(PDO::FETCH_ASSOC);
$codeMap = \Artdon\Centers\Quotation\QuoteCustomerCode::map($db, array_column($custRows, 'id'));
foreach ($custRows as $cu) {
    $cid = (int) $cu['id'];
    $visCode = \Artdon\Centers\Quotation\QuoteCustomerCode::show($codeMap[$cid] ?? '', (string) ($cu['code'] ?? ''));
    $customers[] = [
        'public_id' => (string) $cu['public_id'],
        'code' => $visCode !== '' ? $visCode : (string) ($cu['code'] ?? ''),
        'name' => (string) ($cu['name'] ?? ''),
        'name_en' => (string) ($cu['name_en'] ?? ''),
        'country_code' => (string) ($cu['country_code'] ?? ''),
        'address' => (string) ($cu['address'] ?? ''),
        'owner_user_id' => (int) ($cu['owner_user_id'] ?? 0),
    ];
}

echo json_encode([
    'fx' => $fx,
    'policy' => $policy,
    'std_configs' => $stdConfigs,
    'boms' => $boms,
    'components' => $components,
    'doc_profiles' => $docProfiles,
    'customers' => $customers,
], JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES);
