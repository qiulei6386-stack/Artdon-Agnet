<?php
declare(strict_types=1);

/**
 * Guangzhou ERP parsed supplier documents, catalog, and preview asset bridge handlers.
 */

use Artdon\Centers\Documents\DocumentsCatalogRead;
use Artdon\Centers\Documents\DocumentsCategoryService;
use Artdon\Centers\Documents\DocumentsCos;
use Artdon\Centers\Documents\DocumentsDates;
use Artdon\Centers\Documents\DocumentsHybridSearch;
use Artdon\Centers\Documents\DocumentsParamDefs;
use Artdon\Centers\Documents\DocumentsParamService;
use Artdon\Centers\Documents\DocumentsPolicy;
use Artdon\Centers\Documents\DocumentsPreviewRead;
use Artdon\Centers\Documents\DocumentsProductImages;
use Artdon\Centers\Documents\DocumentsRepository;
use Artdon\Centers\Documents\DocumentsScope;
use Artdon\Centers\Documents\DocumentsSearchService;

function bridge_suppliers_params(PDO $db, array $actor): array
{
    DocumentsPolicy::require($actor, 'view');
    return [
        'param_defs' => DocumentsParamDefs::forClient($db),
        'categories' => DocumentsCategoryService::listActive($db, $actor),
        'suppliers' => array_slice(DocumentsRepository::suppliers($db), 0, 200),
    ];
}

function bridge_fetch_version_enrich(PDO $db, array $versionIds, string $q): array
{
    if (!$versionIds) {
        return ['params' => [], 'chunks' => [], 'assets' => []];
    }
    $marks = implode(',', array_fill(0, count($versionIds), '?'));
    $defs = DocumentsParamDefs::all($db);

    $paramMap = [];
    $pRows = \erp_query(
        $db,
        "SELECT version_id, param_code, num_min, num_max, text_value, page_no, sheet_index, LEFT(snippet, 120) AS snippet, status
         FROM supplier_doc_param_values
         WHERE version_id IN ($marks) AND status <> 'rejected'
         ORDER BY status = 'confirmed' DESC, page_no IS NULL, page_no, created_at",
        $versionIds
    )->fetchAll(PDO::FETCH_ASSOC);
    foreach ($pRows as $r) {
        $vid = (string) $r['version_id'];
        if (count($paramMap[$vid] ?? []) >= 20) {
            continue;
        }
        $def = $defs[$r['param_code']] ?? null;
        $paramMap[$vid][] = [
            'code' => (string) $r['param_code'],
            'name' => $def ? (string) $def['name'] : (string) $r['param_code'],
            'unit' => $def ? (string) $def['unit'] : '',
            'num_min' => $r['num_min'] !== null ? (float) $r['num_min'] : null,
            'num_max' => $r['num_max'] !== null ? (float) $r['num_max'] : null,
            'text' => (string) $r['text_value'],
            'page_no' => $r['page_no'] !== null ? (int) $r['page_no'] : null,
            'sheet_index' => $r['sheet_index'] !== null ? (int) $r['sheet_index'] : null,
            'snippet' => (string) $r['snippet'],
            'status' => (string) $r['status'],
        ];
    }

    $chunkMap = [];
    $kw = trim((string) preg_replace('/\s+/', ' ', $q));
    $firstToken = $kw !== '' ? explode(' ', $kw)[0] : '';
    $cRows = \erp_query(
        $db,
        "SELECT version_id, location_kind, page_no, sheet_index, sheet_name, source_kind, LEFT(content_text, 420) AS excerpt
         FROM supplier_doc_search_chunks
         WHERE version_id IN ($marks)
         ORDER BY page_no IS NULL, page_no, sheet_index LIMIT 300",
        $versionIds
    )->fetchAll(PDO::FETCH_ASSOC);
    foreach ($cRows as $c) {
        $vid = (string) $c['version_id'];
        if ($firstToken !== '' && count($chunkMap[$vid] ?? []) < 5) {
            if (mb_stripos((string) $c['excerpt'], $firstToken) !== false) {
                $chunkMap[$vid][] = $c;
                continue;
            }
        }
        if (count($chunkMap[$vid] ?? []) < 3) {
            $chunkMap[$vid][] = $c;
        }
    }

    $assetMap = [];
    $aRows = \erp_query(
        $db,
        "SELECT version_id, asset_kind, asset_slot, mime_type, width, height
         FROM supplier_doc_preview_assets
         WHERE version_id IN ($marks)
           AND asset_kind IN ('cover_thumb', 'page_thumb', 'excel_media_thumb')
         ORDER BY FIELD(asset_kind, 'cover_thumb', 'page_thumb', 'excel_media_thumb'), asset_slot",
        $versionIds
    )->fetchAll(PDO::FETCH_ASSOC);
    foreach ($aRows as $a) {
        $vid = (string) $a['version_id'];
        if (count($assetMap[$vid] ?? []) >= 7) {
            continue;
        }
        $assetMap[$vid][] = [
            'asset_kind' => (string) $a['asset_kind'],
            'asset_slot' => (string) $a['asset_slot'],
            'mime_type' => (string) $a['mime_type'],
            'width' => $a['width'] !== null ? (int) $a['width'] : null,
            'height' => $a['height'] !== null ? (int) $a['height'] : null,
        ];
    }

    return ['params' => $paramMap, 'chunks' => $chunkMap, 'assets' => $assetMap];
}

function bridge_suppliers_search(PDO $db, array $actor, array $body): array
{
    DocumentsPolicy::require($actor, 'view');
    $q = trim((string) ($body['q'] ?? ''));
    $limit = max(1, min(20, (int) ($body['limit'] ?? 10)));
    $filters = [
        'q' => $q,
        'doc_type' => (string) ($body['doc_type'] ?? ''),
        'supplier' => (string) ($body['supplier'] ?? 'all'),
        'category' => (string) ($body['category'] ?? 'all'),
    ];
    if (isset($body['params']) && is_array($body['params']) && $body['params'] !== []) {
        $filters['params'] = json_encode($body['params'], JSON_UNESCAPED_UNICODE);
    } elseif (isset($body['params']) && is_string($body['params']) && trim($body['params']) !== '') {
        $filters['params'] = trim($body['params']);
    }

    $res = DocumentsSearchService::search($db, $actor, $filters);
    $relaxed = false;
    if (($res['totalMatched'] ?? 0) === 0 && !empty($filters['params']) && $q !== '') {
        $relaxedFilters = $filters;
        unset($relaxedFilters['params']);
        $res = DocumentsSearchService::search($db, $actor, $relaxedFilters);
        $relaxed = ($res['totalMatched'] ?? 0) > 0;
    }

    $docsSlice = array_slice($res['docs'] ?? [], 0, $limit);
    $verIds = array_values(array_unique(array_filter(array_map(
        static fn($d) => (string) ($d['matchedVersionId'] ?: $d['currentVersionId'] ?: ''),
        $docsSlice
    ))));
    $enrich = bridge_fetch_version_enrich($db, $verIds, $q);

    $outDocs = [];
    foreach ($docsSlice as $d) {
        $vid = (string) ($d['matchedVersionId'] ?: $d['currentVersionId'] ?: '');
        $outDocs[] = [
            'document_id' => (string) ($d['id'] ?? ''),
            'version_id' => $vid,
            'title' => (string) ($d['title'] ?? ''),
            'doc_type' => (string) ($d['docType'] ?? ''),
            'supplier_code' => (string) ($d['supplierCode'] ?? ''),
            'supplier_name' => (string) ($d['supplierName'] ?? ''),
            'category_name' => (string) ($d['categoryName'] ?? ''),
            'match_quality' => (string) ($d['matchQuality'] ?? ''),
            'match_label' => (string) ($d['matchLabel'] ?? ''),
            'quote_expiry' => $d['quoteExpiry'] ?? null,
            'update_due' => $d['updateDue'] ?? null,
            'search_hits' => $d['hits'] ?? [],
            'param_values' => $enrich['params'][$vid] ?? [],
            'chunk_excerpts' => $enrich['chunks'][$vid] ?? [],
            'preview_assets' => $enrich['assets'][$vid] ?? [],
        ];
    }

    $catalog = DocumentsCatalogRead::listProducts($db, $actor, ['q' => $q, 'limit' => $limit]);
    $caps = DocumentsPolicy::caps($actor);

    return [
        'total_matched' => (int) ($res['totalMatched'] ?? 0),
        'truncated' => !empty($res['truncated']),
        'relaxed_fallback' => $relaxed,
        'auto_params' => $res['autoParams'] ?? [],
        'price_hidden' => !($caps['priceView'] ?? false),
        'docs' => $outDocs,
        'catalog_products' => $catalog['products'] ?? [],
    ];
}

function bridge_supplier_doc_detail(PDO $db, array $actor, string $versionId): array
{
    DocumentsPolicy::require($actor, 'view');
    $ver = \erp_query(
        $db,
        "SELECT v.*, d.supplier_code, d.supplier_name_snapshot, d.doc_type, d.title,
                d.owner_department_id, d.visibility_scope, d.created_by, d.status AS doc_status, d.current_version_id
         FROM supplier_doc_versions v
         JOIN supplier_documents d ON d.id = v.document_id
         WHERE v.id = ? AND v.upload_state = 'committed'",
        [$versionId]
    )->fetch(PDO::FETCH_ASSOC);

    if (!$ver || $ver['doc_status'] !== 'active') {
        throw new \ErpInputError('供应商资料版本不存在', 404);
    }
    DocumentsScope::requireDocumentAccess($db, $actor, $ver);

    $paramsRes = DocumentsParamService::listForVersion($db, $actor, $versionId);
    $chunks = \erp_query(
        $db,
        "SELECT location_kind, page_no, sheet_index, sheet_name, source_kind, LEFT(content_text, 600) AS content_text
         FROM supplier_doc_search_chunks
         WHERE version_id = ? ORDER BY sheet_index IS NULL, sheet_index, page_no, id LIMIT 40",
        [$versionId]
    )->fetchAll(PDO::FETCH_ASSOC);

    $assets = \erp_query(
        $db,
        "SELECT asset_kind, asset_slot, mime_type, bytes, width, height
         FROM supplier_doc_preview_assets
         WHERE version_id = ? AND asset_kind IN ('cover_thumb', 'page_thumb', 'page_image', 'excel_media_thumb')
         ORDER BY FIELD(asset_kind, 'cover_thumb', 'page_thumb', 'excel_media_thumb', 'page_image'), asset_slot LIMIT 40",
        [$versionId]
    )->fetchAll(PDO::FETCH_ASSOC);

    return [
        'document' => [
            'document_id' => (string) $ver['document_id'],
            'version_id' => (string) $ver['id'],
            'version_no' => (int) $ver['version_no'],
            'title' => (string) $ver['title'],
            'supplier_code' => (string) ($ver['supplier_code'] ?? ''),
            'supplier_name' => (string) ($ver['supplier_name_snapshot'] ?? ''),
            'doc_type' => (string) $ver['doc_type'],
            'file_format' => (string) ($ver['file_format'] ?? ''),
            'page_count' => $ver['page_count'] !== null ? (int) $ver['page_count'] : null,
            'sheet_count' => $ver['sheet_count'] !== null ? (int) $ver['sheet_count'] : null,
            'quote_date' => $ver['quote_date'] ?: null,
            'quote_valid_until' => $ver['quote_valid_until'] ?: null,
            'quote_expiry' => DocumentsDates::quoteExpiryMeta((string) $ver['doc_type'], $ver['quote_date'] ?? null, $ver['quote_valid_until'] ?? null, DocumentsDates::todayShanghai()),
        ],
        'params' => $paramsRes['values'] ?? [],
        'chunks' => $chunks,
        'assets' => $assets,
    ];
}

function bridge_supplier_stream_asset(PDO $db, array $actor, string $versionId, string $kind, string $slot, string $method): void
{
    DocumentsPreviewRead::streamAsset($db, $actor, $versionId, $kind, $slot, new DocumentsCos(), $method);
}

function bridge_suppliers_visual_search(PDO $db, array $actor, array $body): array
{
    DocumentsPolicy::require($actor, 'view');
    $canPrice = DocumentsPolicy::canViewPrice($actor);
    $limit = max(1, min(12, (int) ($body['limit'] ?? 8)));
    $vecB64 = trim((string) ($body['vec_b64'] ?? ''));

    if ($vecB64 !== '') {
        $raw = base64_decode($vecB64, true);
        if ($raw === false || strlen($raw) !== 384 * 4) {
            throw new \ErpInputError('vec_b64 须为 384 维 float32 向量', 422);
        }
        $qArr = array_values(unpack('g*', $raw) ?: []);
        [$scopeSql, $params] = DocumentsScope::sqlPredicate($db, $actor, 'd');
        $rows = \erp_query(
            $db,
            "SELECT i.id AS img_id, i.visual_vec_blob, l.product_id
             FROM supplier_product_images i
             JOIN supplier_documents d ON d.id=i.document_id AND d.status='active' AND $scopeSql
             JOIN supplier_product_image_links l ON l.image_id=i.id
             JOIN supplier_product_index p ON p.id=l.product_id AND p.is_active=1
             WHERE i.visual_vec_blob IS NOT NULL AND i.review_status<>'rejected'",
            $params
        )->fetchAll(PDO::FETCH_ASSOC);

        $best = [];
        foreach ($rows as $r) {
            $sim = DocumentsHybridSearch::cosine($qArr, (string) $r['visual_vec_blob']);
            $pid = (string) $r['product_id'];
            if (!isset($best[$pid]) || $sim > $best[$pid]['score']) {
                $best[$pid] = ['score' => $sim, 'imgId' => (string) $r['img_id']];
            }
        }
        uasort($best, static fn(array $a, array $b): int => ($b['score'] <=> $a['score']));
        $topIds = array_slice(array_keys($best), 0, $limit);
        $items = $topIds ? DocumentsCatalogRead::hydrateByIds($db, $actor, $topIds, $canPrice) : [];
        foreach ($items as &$it) {
            $b = $best[$it['id']] ?? ['score' => 0.0, 'imgId' => ''];
            $it['visualScore'] = round((float) $b['score'], 4);
            $it['matchedImageId'] = (string) $b['imgId'];
        }
        unset($it);
        usort($items, static fn(array $a, array $b): int => ($b['visualScore'] <=> $a['visualScore']));
        return ['matches' => $items, 'total_indexed' => count($rows), 'price_hidden' => !$canPrice, 'model' => 'dinov2-small-quantized-v1'];
    }

    $res = DocumentsProductImages::searchByImage($db, $actor, $body);
    $matches = array_slice($res['matches'] ?? [], 0, $limit);
    return ['matches' => $matches, 'total_indexed' => count($matches), 'price_hidden' => !$canPrice, 'model' => (string) ($res['model'] ?? 'dinov2-small-quantized-v1')];
}

function bridge_supplier_stream_product_image(PDO $db, array $actor, string $imageId, string $kind, string $method): void
{
    DocumentsProductImages::streamImage($db, $actor, $imageId, $kind === 'hd' ? 'hd' : 'thumb', new DocumentsCos(), $method);
}
