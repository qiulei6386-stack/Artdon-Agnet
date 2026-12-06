<?php
declare(strict_types=1);

function gz_classify_row(array $row): string
{
    $slot = (string) ($row['slot'] ?? '');
    if (in_array($slot, ['led', 'connector', 'driver', 'optic', 'extra'], true)) {
        return $slot;
    }
    $code = strtoupper(trim((string) ($row['code'] ?? '')));
    $name = trim((string) ($row['name'] ?? ''));
    $cat = trim((string) ($row['category'] ?? ''));
    if (preg_match('/^LED[-_]/', $code) || in_array($cat, ['光源', '芯片', 'LED'], true)) {
        return 'led';
    }
    if (preg_match('/^PSU[-_]/', $code) || in_array($cat, ['电源', '驱动'], true)
        || preg_match('/恒流驱动|驱动电源|LED\s*DRIVER/iu', $name)) {
        return 'driver';
    }
    if (preg_match('/^OPT[-_]/', $code) || in_array($cat, ['光学件', '光学'], true)
        || preg_match('/反射杯|防护透镜|光学透镜/u', $name)) {
        return 'optic';
    }
    if (preg_match('/^(?:CON|CONNECTOR)[-_]/', $code) || $cat === '接头'
        || preg_match('/接头|快接端子|连接器|CONNECTOR/iu', $name)) {
        return 'connector';
    }
    return 'extra';
}

function gz_core_component(array $row): bool
{
    return in_array(gz_classify_row($row), ['led', 'driver', 'optic'], true);
}

function gz_num($v, float $default = 0.0): float
{
    return ($v !== null && $v !== '' && !is_bool($v) && is_numeric($v)) ? (float) $v : $default;
}

function gz_dim_val($v)
{
    if ($v === null || $v === '' || !is_numeric($v)) {
        return '';
    }
    $n = (float) $v;
    return ($n > 0 && $n <= 100000) ? (0 + $n) : '';
}

function gz_calc_bom(array $record): array
{
    $rows = is_array($record['rows'] ?? null) ? $record['rows'] : [];
    $resRows = [];
    $material = 0.0;
    $processing = 0.0;
    $surface = 0.0;
    foreach ($rows as $idx => $row) {
        $rid = (string) ($row['id'] ?? ('row-' . $idx));
        $qty = gz_num($row['qty'] ?? 1, 1.0);
        $baseQty = max(gz_num($row['baseQty'] ?? 1, 1.0), 1e-9);
        $lossPct = gz_num($row['lossPct'] ?? 0, 0.0);
        $eff = $qty / $baseQty * (1.0 + $lossPct / 100.0);
        $m = $eff * gz_num($row['price'] ?? 0, 0.0);
        $p = $eff * gz_num($row['processing'] ?? 0, 0.0);
        $s = $eff * (gz_num($row['surfaceCost'] ?? 0, 0.0) * gz_num($row['surfaceQty'] ?? 1, 1.0) + gz_num($row['surfaceCost2'] ?? 0, 0.0));
        $material += $m;
        $processing += $p;
        $surface += $s;
        $resRows[] = [
            'id' => $rid, 'effectiveQty' => round($eff, 6), 'material' => round($m, 6),
            'processing' => round($p, 6), 'surface' => round($s, 6), 'subtotal' => round($m + $p + $s, 6),
        ];
    }
    $labor = gz_num($record['labor'] ?? 0, 0.0);
    $pkg = gz_num($record['packaging'] ?? 0, 0.0);
    $batchQty = max(1, (int) round(gz_num($record['batchQty'] ?? 1, 1.0)));
    $marginPct = min(99.99, max(0.0, gz_num($record['marginPct'] ?? 30, 30.0)));
    $total = $material + $processing + $surface + $labor + $pkg;
    $suggested = $total / (1.0 - $marginPct / 100.0);
    return [
        'rows' => $resRows, 'material' => round($material, 6), 'processing' => round($processing, 6),
        'surface' => round($surface, 6), 'labor' => $labor, 'packaging' => $pkg,
        'total' => round($total, 6), 'batchTotal' => round($total * $batchQty, 6),
        'suggestedPrice' => round($suggested, 6), 'profit' => round($suggested - $total, 6),
        'margin' => $marginPct, 'valid' => true, 'errors' => [],
    ];
}

function gz_load_product_bundle(PDO $db, string $model): array
{
    $b = \erp_query($db, "SELECT id, sheet_uid, model, name, stage, revision, payload_json FROM bom_cost_sheets WHERE lower(model)=lower(?) ORDER BY updated_at DESC, id DESC LIMIT 1", [$model])->fetch(PDO::FETCH_ASSOC);
    $cm = \erp_query($db, "SELECT id, model_no, product_name, category, web_series, web_dimensions, dim_outer_d, dim_height, dim_length, dim_width, dim_opening, dimension_type, web_image_url, web_drawing_url, source_payload_json FROM catalog_models WHERE lower(model_no)=lower(?) LIMIT 1", [$model])->fetch(PDO::FETCH_ASSOC) ?: [];

    $dimData = [
        'length' => gz_dim_val($cm['dim_length'] ?? ''), 'width' => gz_dim_val($cm['dim_width'] ?? ''),
        'height' => gz_dim_val($cm['dim_height'] ?? ''), 'diameter' => gz_dim_val($cm['dim_outer_d'] ?? ''),
        'cutout' => gz_dim_val($cm['dim_opening'] ?? ''),
    ];
    $parts = $dimData['diameter'] !== '' ? ['Ø' . $dimData['diameter']] : [];
    $box = array_values(array_filter([$dimData['length'], $dimData['width'], $dimData['height']], static fn($v): bool => $v !== ''));
    if ($box) {
        $parts[] = implode('×', $box);
    }
    $dimText = $parts ? (implode(' / ', $parts) . ' mm') : trim((string) ($cm['web_dimensions'] ?? ''));
    $cutoutText = $dimData['cutout'] !== '' ? ('Ø' . $dimData['cutout'] . ' mm') : '';
    $imgUrl = trim((string) ($cm['web_image_url'] ?? ''));
    $drwUrl = trim((string) ($cm['web_drawing_url'] ?? ''));
    $sp = json_decode((string) ($cm['source_payload_json'] ?? ''), true) ?: [];

    $record = null;
    $calc = null;
    $bomId = '';
    if ($b) {
        $record = json_decode((string) $b['payload_json'], true) ?: [];
        unset($record['snapshots'], $record['history']);
        $record['currency'] = 'CNY';
        $record['labor'] = gz_num($record['labor'] ?? 0, 0.0);
        $record['packaging'] = gz_num($record['packaging'] ?? 0, 0.0);
        $record['batchQty'] = max(1, (int) round(gz_num($record['batchQty'] ?? 1, 1.0)));
        $record['marginPct'] = min(99.99, max(0.0, gz_num($record['marginPct'] ?? 30, 30.0)));
        $bomId = (string) ($record['id'] ?? $b['sheet_uid']);
        $record['id'] = $bomId;
        $record['model'] = (string) ($record['model'] ?? $b['model']);
        $record['version'] = (string) ($record['version'] ?? 'V1');
        $record['stage'] = (string) ($record['stage'] ?? $b['stage'] ?? '预审');
        $calc = gz_calc_bom($record);
    }

    $mimeFor = static function (string $url): string {
        $ext = strtolower((string) pathinfo((string) parse_url($url, PHP_URL_PATH), PATHINFO_EXTENSION));
        return ['png' => 'image/png', 'jpg' => 'image/jpeg', 'jpeg' => 'image/jpeg', 'webp' => 'image/webp', 'gif' => 'image/gif'][$ext] ?? '';
    };
    $nameEn = trim((string) ($cm['product_name'] ?? '')) ?: trim((string) ($b['name'] ?? '')) ?: $model;
    return [
        'bom' => $b ?: null, 'bomId' => $bomId, 'revision' => (int) ($b['revision'] ?? 1),
        'record' => $record, 'calc' => $calc,
        'namingId' => !empty($cm['id']) ? ('legacy-nm-' . (int) $cm['id']) : '',
        'nameEn' => $nameEn, 'nameCn' => trim((string) ($b['name'] ?? $nameEn)),
        'series' => trim((string) ($cm['web_series'] ?? ($record['series'] ?? ''))),
        'category' => trim((string) ($cm['category'] ?? ($record['category'] ?? ''))),
        'shape' => trim((string) ($cm['dimension_type'] ?? '')),
        'dimensions' => $dimText, 'dimensionData' => $dimData, 'cutoutText' => $cutoutText,
        'productMedia' => str_starts_with($imgUrl, 'https://') ? ['kind' => 'url', 'url' => $imgUrl, 'name' => basename($imgUrl), 'mime' => $mimeFor($imgUrl)] : null,
        'drawingMedia' => str_starts_with($drwUrl, 'https://') ? ['kind' => 'url', 'url' => $drwUrl, 'name' => basename($drwUrl), 'mime' => $mimeFor($drwUrl)] : null,
        'catalogPower' => trim((string) ($sp['power_text'] ?? '')),
        'catalogBeam' => trim((string) ($sp['beam_angle_text'] ?? '')),
    ];
}

function gz_parse_accessory_specs(string $slot, array $comp): array
{
    $raw = trim(implode(' ', array_filter([(string) ($comp['name'] ?? ''), (string) ($comp['spec'] ?? '')])));
    if ($raw === '') {
        return [];
    }
    $found = [];
    if (($slot === 'led' || $slot === 'driver') && preg_match('/\b(\d+(?:\.\d+)?(?:\s*[-\~\/]\s*\d+(?:\.\d+)?)?\s*W)\b/i', $raw, $m)) {
        $found['power'] = strtoupper(preg_replace('/\s+/', '', $m[1]));
    }
    if ($slot === 'led') {
        if (preg_match('/\b(\d{4,5}(?:\s*[-\~\/]\s*\d{4,5})?\s*K)\b/i', $raw, $m)) $found['cct'] = strtoupper(preg_replace('/\s+/', '', $m[1]));
        if (preg_match('/(?:CRI|Ra)\s*[≥>=:：]?\s*(\d{2}(?:\.\d+)?\+?)/iu', $raw, $m)) $found['cri'] = 'CRI' . $m[1];
    }
    if ($slot === 'driver') {
        if (preg_match('/\b(?:(?:AC|DC)\s*)?(\d{2,3}(?:\s*[-\~]\s*\d{2,3})?\s*V(?:AC|DC)?)\b/i', $raw, $m)) {
            $found['voltage'] = strtoupper(preg_replace('/\s+/', '', $m[0]));
        }
        $rules = [
            ['/DALI[\s-]*DT8/i', 'DALI DT8'], ['/DALI[\s-]*DT6/i', 'DALI DT6'], ['/\bDALI\b/i', 'DALI'],
            ['/0\s*[-\~]\s*10\s*V/i', '0-10V'], ['/1\s*[-\~]\s*10\s*V/i', '1-10V'], ['/TRIAC|可控硅/iu', 'TRIAC'],
            ['/Casambi/i', 'Casambi'], ['/Zigbee/i', 'Zigbee'], ['/\bPWM\b/i', 'PWM'], ['/非调光/u', '非调光'],
        ];
        foreach ($rules as [$re, $lbl]) {
            if (preg_match($re, $raw)) { $found['dimming'] = $lbl; break; }
        }
    }
    if ($slot === 'optic' && preg_match('/\b(\d{1,3}(?:\s*[-\~\/×x*]\s*\d{1,3})?)\s*(?:°|º|度)/iu', $raw, $m)) {
        $found['beam'] = str_ireplace(['×', 'x'], '*', preg_replace('/\s+/', '', $m[1])) . '°';
    }
    return $found;
}

function gz_auto_specs(array $rows): array
{
    $out = ['power' => '', 'cct' => '', 'cri' => '', 'beam' => '', 'finish' => '', 'voltage' => '', 'dimming' => '', 'ip' => '', 'warranty' => ''];
    foreach ($rows as $r) {
        $slot = gz_classify_row($r);
        $s = (string) ($r['spec'] ?? '');
        if ($slot === 'led') {
            if ($out['power'] === '' && preg_match('/\d+(?:\.\d+)?\s*W/i', $s, $m)) $out['power'] = $m[0];
            if ($out['cct'] === '' && preg_match('/\d{4,5}\s*K/i', $s, $m)) $out['cct'] = $m[0];
            if ($out['cri'] === '' && preg_match('/CRI\s*[≥>=]*\s*\d+/iu', $s, $m)) $out['cri'] = $m[0];
        } elseif ($slot === 'optic' && $out['beam'] === '' && preg_match('/\d+\s*°/u', $s, $m)) {
            $out['beam'] = $m[0];
        } elseif ($slot === 'driver') {
            if ($out['voltage'] === '' && preg_match('/\d+\s*[–-]\s*\d+\s*V|\d+\s*V/iu', $s, $m)) $out['voltage'] = $m[0];
            if ($out['dimming'] === '') {
                $out['dimming'] = preg_match('/DALI/i', $s) ? 'DALI' : (preg_match('/TRIAC|可控硅/iu', $s) ? 'TRIAC' : (preg_match('/非调光/u', $s) ? '非调光' : ''));
            }
        }
        if ($out['finish'] === '' && !empty($r['surface'])) $out['finish'] = trim((string) $r['surface']);
    }
    return $out;
}
