<?php
declare(strict_types=1);

/**
 * Guangzhou ERP Stage 3 structured candidate evidence extractor.
 * Pulls matched supplier chunks, Excel cell rows with COS product images, and PDF page refs.
 */

use Artdon\Centers\Documents\DocumentsCos;
use Artdon\Centers\Documents\DocumentsDates;
use Artdon\Centers\Documents\DocumentsPolicy;
use Artdon\Centers\Documents\DocumentsScope;

function bridge_redact_prices(string $text): string
{
    $p = '/(?:￥|¥|\$|单价|套件价格|价格体系|价格|RMB|USD|EUR)\s*[:：]?\s*[0-9]+(?:\.[0-9]+)?(?:\s*元)?/iu';
    return (string) preg_replace($p, '[价格已权限隐藏]', $text);
}

function bridge_cell_str($val): string
{
    if (is_array($val)) {
        $val = $val['v'] ?? $val['text'] ?? $val['w'] ?? '';
    }
    return trim(preg_replace('/\s+/', ' ', (string) $val));
}

function bridge_row_hit_score(string $text, array $terms, ?float $cutoutMm, ?float $powerW): int
{
    $score = 0;
    $low = mb_strtolower($text, 'UTF-8');
    if ($cutoutMm !== null && $cutoutMm > 0) {
        $cs = (string) ((float) $cutoutMm == (int) $cutoutMm ? (int) $cutoutMm : $cutoutMm);
        if (preg_match('/(?:开孔|φ|ɸ|Φ|cutout)\s*[:：]?\s*' . preg_quote($cs, '/') . '\b/iu', $text)) {
            $score += 12;
        } elseif (preg_match('/\b' . preg_quote($cs, '/') . '\s*mm\b/iu', $text)) {
            $score += 5;
        }
    }
    if ($powerW !== null && $powerW > 0) {
        $ps = (string) ((float) $powerW == (int) $powerW ? (int) $powerW : $powerW);
        if (preg_match('/\b' . preg_quote($ps, '/') . '\s*w\b/iu', $text)) {
            $score += 6;
        }
    }
    foreach ($terms as $t) {
        $t = trim((string) $t);
        if ($t !== '' && mb_stripos($low, mb_strtolower($t, 'UTF-8')) !== false) {
            $score += 3;
        }
    }
    return $score;
}

function bridge_extract_excel_sheets(PDO $db, DocumentsCos $cos, string $versionId, array $chunks, array $assetSet, array $terms, ?float $cutoutMm, ?float $powerW, bool $canPrice): array
{
    if (!$cos->isConfigured()) {
        return [];
    }
    $sheetSeen = [];
    $out = [];
    foreach ($chunks as $c) {
        if ($c['sheet_index'] === null) {
            continue;
        }
        $sIdx = (int) $c['sheet_index'];
        if (isset($sheetSeen[$sIdx]) || count($out) >= 3) {
            continue;
        }
        $sheetSeen[$sIdx] = true;
        $oneBased = $sIdx + 1;
        $scRows = \erp_query(
            $db,
            "SELECT asset_slot, object_key FROM supplier_doc_preview_assets
             WHERE version_id=? AND asset_kind='sheet_chunk' AND asset_slot LIKE ? ORDER BY asset_slot ASC LIMIT 2",
            [$versionId, "s{$oneBased}_p%"]
        )->fetchAll(PDO::FETCH_ASSOC);

        foreach ($scRows as $sc) {
            try {
                $obj = $cos->getObject((string) $sc['object_key'], 524288);
                $data = json_decode((string) $obj['body'], true);
            } catch (\Throwable $e) {
                continue;
            }
            if (!is_array($data) || empty($data['rows'])) {
                continue;
            }
            $rowImgMap = [];
            foreach (($data['images'] ?? []) as $coord => $slotOrList) {
                $rNo = (int) explode(':', (string) $coord)[0];
                $slots = is_array($slotOrList) ? $slotOrList : [$slotOrList];
                foreach ($slots as $sl) {
                    $slStr = trim((string) $sl);
                    if ($slStr !== '') {
                        $rowImgMap[$rNo][] = $slStr;
                    }
                }
            }
            foreach ($rowImgMap as $k => $v) {
                $rowImgMap[$k] = array_values(array_unique($v));
            }

            $headers = [];
            $colLabels = [];
            $candidates = [];
            foreach ($data['rows'] as $rowObj) {
                $rNo = (int) ($rowObj['r'] ?? 0);
                $cellsRaw = is_array($rowObj['cells'] ?? null) ? $rowObj['cells'] : [];
                $cells = [];
                foreach ($cellsRaw as $colIdx => $cellVal) {
                    $str = bridge_cell_str($cellVal);
                    if ($str !== '') {
                        $cells[(string) $colIdx] = $str;
                    }
                }
                if (!$cells) {
                    continue;
                }
                if ($rNo <= 5 && count($headers) < 4) {
                    $headers[] = ['r' => $rNo, 'cells' => $cells];
                    foreach ($cells as $colIdx => $lbl) {
                        if (preg_match('/(单价|价格|RMB|USD|price|金额|元)/iu', $lbl)) {
                            $colLabels[(string) $colIdx] = true;
                        }
                    }
                }
                if ($rNo <= 3 && count($cells) <= 2) {
                    continue;
                }
                $joined = implode(' | ', $cells);
                $imgs = $rowImgMap[$rNo] ?? $rowImgMap[$rNo - 1] ?? $rowImgMap[$rNo + 1] ?? [];
                if (!$canPrice) {
                    foreach ($cells as $ci => $cv) {
                        if (isset($colLabels[(string) $ci])) {
                            $cells[$ci] = '[价格已权限隐藏]';
                        } else {
                            $cells[$ci] = bridge_redact_prices($cv);
                        }
                    }
                    $joined = implode(' | ', $cells);
                }
                $imgRefs = [];
                foreach (array_slice($imgs, 0, 2) as $sl) {
                    if (isset($assetSet["excel_media_thumb:{$sl}"])) {
                        $imgRefs[] = ['asset_kind' => 'excel_media_thumb', 'asset_slot' => $sl];
                    }
                    if (isset($assetSet["excel_media_view:{$sl}"])) {
                        $imgRefs[] = ['asset_kind' => 'excel_media_view', 'asset_slot' => $sl];
                    }
                }
                $candidates[] = [
                    'row_no' => $rNo,
                    'score' => bridge_row_hit_score($joined, $terms, $cutoutMm, $powerW) + ($imgRefs ? 1 : 0),
                    'cells' => $cells,
                    'image_slots' => $imgRefs,
                ];
            }
            usort($candidates, static fn($a, $b) => ($b['score'] <=> $a['score']) ?: ($a['row_no'] <=> $b['row_no']));
            $out[] = [
                'sheet_index' => $sIdx,
                'sheet_name' => (string) ($c['sheet_name'] ?? ''),
                'sheet_slot' => (string) $sc['asset_slot'],
                'header_rows' => $headers,
                'matched_rows' => array_slice($candidates, 0, 8),
            ];
        }
    }
    return $out;
}

function bridge_suppliers_extract_candidates(PDO $db, array $actor, array $body): array
{
    DocumentsPolicy::require($actor, 'view');
    $canPrice = DocumentsPolicy::canViewPrice($actor);
    $verIds = array_values(array_unique(array_filter(array_map('strval', (array) ($body['version_ids'] ?? [])))));
    $verIds = array_slice($verIds, 0, 5);
    if (!$verIds) {
        return ['documents' => [], 'can_view_price' => $canPrice];
    }

    $terms = array_values(array_filter(array_map('trim', (array) ($body['keywords'] ?? []))));
    $cutoutMm = isset($body['cutout_mm']) && is_numeric($body['cutout_mm']) ? (float) $body['cutout_mm'] : null;
    $powerW = isset($body['power_w']) && is_numeric($body['power_w']) ? (float) $body['power_w'] : null;
    $maxChunks = max(1, min(8, (int) ($body['max_chunks_per_doc'] ?? 4)));
    $cos = new DocumentsCos();
    $today = DocumentsDates::todayShanghai();
    $docsOut = [];

    foreach ($verIds as $vid) {
        $ver = \erp_query(
            $db,
            "SELECT v.*, d.supplier_code, d.supplier_name_snapshot, d.doc_type, d.title,
                    d.owner_department_id, d.visibility_scope, d.created_by, d.status AS doc_status, d.current_version_id
             FROM supplier_doc_versions v
             JOIN supplier_documents d ON d.id = v.document_id
             WHERE v.id = ? AND v.upload_state = 'committed'",
            [$vid]
        )->fetch(PDO::FETCH_ASSOC);
        if (!$ver || $ver['doc_status'] !== 'active') {
            continue;
        }
        DocumentsScope::requireDocumentAccess($db, $actor, $ver);

        $allAssets = \erp_query(
            $db,
            "SELECT asset_kind, asset_slot FROM supplier_doc_preview_assets
             WHERE version_id = ? AND asset_kind IN ('cover_thumb', 'page_thumb', 'page_image', 'excel_media_thumb', 'excel_media_view')",
            [$vid]
        )->fetchAll(PDO::FETCH_ASSOC);
        $assetSet = [];
        foreach ($allAssets as $a) {
            $assetSet[$a['asset_kind'] . ':' . $a['asset_slot']] = true;
        }

        $chunks = \erp_query(
            $db,
            "SELECT location_kind, page_no, sheet_index, sheet_name, source_kind, content_text
             FROM supplier_doc_search_chunks WHERE version_id = ? ORDER BY page_no IS NULL, page_no, sheet_index LIMIT 250",
            [$vid]
        )->fetchAll(PDO::FETCH_ASSOC);
        foreach ($chunks as &$ck) {
            $ck['_score'] = bridge_row_hit_score((string) $ck['content_text'], $terms, $cutoutMm, $powerW);
        }
        unset($ck);
        usort($chunks, static fn($a, $b) => ($b['_score'] <=> $a['_score']));
        $topChunks = array_slice($chunks, 0, $maxChunks);

        $chunkList = [];
        foreach ($topChunks as $ck) {
            $txt = mb_substr((string) $ck['content_text'], 0, 2200, 'UTF-8');
            if (!$canPrice) {
                $txt = bridge_redact_prices($txt);
            }
            $pageImgs = [];
            if ($ck['page_no'] !== null) {
                $pSlot = sprintf('p%04d', (int) $ck['page_no']);
                if (isset($assetSet["page_thumb:{$pSlot}"])) {
                    $pageImgs[] = ['asset_kind' => 'page_thumb', 'asset_slot' => $pSlot];
                }
                if (isset($assetSet["page_image:{$pSlot}"])) {
                    $pageImgs[] = ['asset_kind' => 'page_image', 'asset_slot' => $pSlot];
                }
            }
            $chunkList[] = [
                'location_kind' => (string) $ck['location_kind'],
                'page_no' => $ck['page_no'] !== null ? (int) $ck['page_no'] : null,
                'sheet_index' => $ck['sheet_index'] !== null ? (int) $ck['sheet_index'] : null,
                'sheet_name' => (string) ($ck['sheet_name'] ?? ''),
                'score' => (int) $ck['_score'],
                'content_text' => $txt,
                'page_assets' => $pageImgs,
            ];
        }

        $excelSheets = ($ver['file_format'] ?? '') === 'excel'
            ? bridge_extract_excel_sheets($db, $cos, $vid, $topChunks, $assetSet, $terms, $cutoutMm, $powerW, $canPrice)
            : [];

        $docsOut[] = [
            'document_id' => (string) $ver['document_id'],
            'version_id' => (string) $ver['id'],
            'version_no' => (int) ($ver['version_no'] ?? 1),
            'title' => (string) $ver['title'],
            'supplier_code' => (string) ($ver['supplier_code'] ?? ''),
            'supplier_name' => (string) ($ver['supplier_name_snapshot'] ?? ''),
            'doc_type' => (string) ($ver['doc_type'] ?? ''),
            'file_format' => (string) ($ver['file_format'] ?? ''),
            'quote_date' => $ver['quote_date'] ?: null,
            'quote_valid_until' => $ver['quote_valid_until'] ?: null,
            'quote_expiry' => DocumentsDates::quoteExpiryMeta((string) $ver['doc_type'], $ver['quote_date'] ?? null, $ver['quote_valid_until'] ?? null, $today),
            'can_view_price' => $canPrice,
            'cover_asset' => isset($assetSet['cover_thumb:cover']) ? ['asset_kind' => 'cover_thumb', 'asset_slot' => 'cover'] : null,
            'chunks' => $chunkList,
            'excel_sheets' => $excelSheets,
        ];
    }

    return ['documents' => $docsOut, 'can_view_price' => $canPrice];
}
