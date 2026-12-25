<?php
declare(strict_types=1);

const GZ_RESEARCH_DIR = '/www/server/artdon_runtime/new_erp/customer-research';

function gz_res_utc(?string $raw): ?string {
    $s = trim((string) $raw);
    if ($s === '') return null;
    try {
        $dt = new DateTimeImmutable($s);
        return $dt->setTimezone(new DateTimeZone('UTC'))->format('Y-m-d H:i:s.u');
    } catch (Throwable $e) {
        return null;
    }
}

function gz_res_table_exists(PDO $db, string $name): bool {
    return (bool) erp_query(
        $db,
        "SELECT 1 FROM information_schema.tables WHERE table_schema = DATABASE() AND table_name = ? LIMIT 1",
        [$name]
    )->fetchColumn();
}

function gz_res_unlink_if_unused(PDO $db, string $storageKey, string $mimeType): void {
    if (!preg_match('/\A[a-f0-9]{64}\z/D', $storageKey)) return;
    $cnt = (int) erp_query($db, "SELECT COUNT(*) FROM customer_research_files WHERE storage_key = ?", [$storageKey])->fetchColumn();
    if ($cnt > 0) return;
    $ext = $mimeType === 'application/pdf' ? 'pdf' : 'jpg';
    $path = GZ_RESEARCH_DIR . '/' . $storageKey . '.' . $ext;
    if (is_file($path) && !is_link($path)) @unlink($path);
}

function upsert_customer_research_dossier(PDO $db, int $customerId, array $lead): array {
    if (!gz_res_table_exists($db, 'customer_research_dossiers') || !gz_res_table_exists($db, 'customer_research_files')) {
        return ['skipped' => 'table_missing'];
    }
    $rj = is_array($lead['research_json'] ?? null) ? $lead['research_json'] : [];
    $files = is_array($lead['local_research_files'] ?? null) ? $lead['local_research_files'] : [];
    if ($rj === [] && $files === []) {
        return ['skipped' => 'empty'];
    }

    $validKinds = ['pdf', 'streetview', 'place', 'product', 'case', 'gallery', 'other'];
    $leadId = (int) ($lead['id'] ?? 0);
    $existingRows = erp_query(
        $db,
        "SELECT id, public_id, source_name, storage_key, mime_type FROM customer_research_files WHERE customer_id = ?",
        [$customerId]
    )->fetchAll(PDO::FETCH_ASSOC);
    $existingByName = [];
    foreach ($existingRows as $er) $existingByName[(string) $er['source_name']] = $er;

    $keptNames = [];
    $oldUnlink = [];
    $pdfPublicId = null;
    $imgCount = 0;

    foreach ($files as $idx => $f) {
        if (!is_array($f)) continue;
        $sourceName = mb_substr(trim((string) ($f['source_name'] ?? '')), 0, 80, 'UTF-8');
        $storageKey = strtolower(trim((string) ($f['storage_key'] ?? '')));
        $sha = strtolower(trim((string) ($f['sha256'] ?? '')));
        $mime = trim((string) ($f['mime_type'] ?? ''));
        $kind = trim((string) ($f['file_kind'] ?? 'other'));
        $byteSize = (int) ($f['byte_size'] ?? 0);
        if ($sourceName === '' || !preg_match('/\A[a-f0-9]{64}\z/D', $storageKey) || !preg_match('/\A[a-f0-9]{64}\z/D', $sha)) continue;
        if (!in_array($mime, ['application/pdf', 'image/jpeg'], true) || $byteSize <= 0) continue;
        if (!in_array($kind, $validKinds, true)) $kind = 'other';

        $ext = $mime === 'application/pdf' ? 'pdf' : 'jpg';
        $path = GZ_RESEARCH_DIR . '/' . $storageKey . '.' . $ext;
        if (!is_file($path) || is_link($path) || (int) filesize($path) !== $byteSize) continue;

        $caption = mb_substr(trim((string) ($f['caption'] ?? '')), 0, 240, 'UTF-8');
        $meta = is_array($f['meta'] ?? null) ? $f['meta'] : [];
        $metaJson = $meta !== [] ? json_encode($meta, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES) : null;
        $sortOrder = max(0, min(65000, (int) ($f['sort_order'] ?? $idx)));

        if (isset($existingByName[$sourceName])) {
            $old = $existingByName[$sourceName];
            $pubId = (string) $old['public_id'];
            erp_query(
                $db,
                "UPDATE customer_research_files
                 SET tokyo_lead_id=?, file_kind=?, caption=?, meta_json=?, storage_key=?, sha256=?,
                     mime_type=?, byte_size=?, sort_order=?, updated_at=UTC_TIMESTAMP(6)
                 WHERE id=?",
                [$leadId ?: null, $kind, $caption, $metaJson, $storageKey, $sha, $mime, $byteSize, $sortOrder, (int) $old['id']]
            );
            if ((string) $old['storage_key'] !== $storageKey) {
                $oldUnlink[] = [(string) $old['storage_key'], (string) $old['mime_type']];
            }
        } else {
            $pubId = customer_uuid();
            erp_query(
                $db,
                "INSERT INTO customer_research_files
                 (public_id, customer_id, tokyo_lead_id, file_kind, source_name, caption, meta_json,
                  storage_key, sha256, mime_type, byte_size, sort_order, created_at, updated_at)
                 VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, UTC_TIMESTAMP(6), UTC_TIMESTAMP(6))",
                [$pubId, $customerId, $leadId ?: null, $kind, $sourceName, $caption, $metaJson, $storageKey, $sha, $mime, $byteSize, $sortOrder]
            );
        }
        $keptNames[$sourceName] = true;
        if ($kind === 'pdf') $pdfPublicId = $pubId;
        else $imgCount++;
    }

    foreach ($existingByName as $sName => $old) {
        if (isset($keptNames[$sName])) continue;
        erp_query($db, "DELETE FROM customer_research_files WHERE id = ?", [(int) $old['id']]);
        $oldUnlink[] = [(string) $old['storage_key'], (string) $old['mime_type']];
    }
    foreach ($oldUnlink as [$k, $m]) gz_res_unlink_if_unused($db, $k, $m);

    $fitGrade = mb_substr(strtoupper(trim((string) ($rj['fit_grade'] ?? ''))), 0, 8, 'UTF-8');
    $fitScore = isset($rj['fit_score']) && is_numeric($rj['fit_score']) ? max(0, min(100, (int) $rj['fit_score'])) : null;
    $custLevel = mb_substr(trim((string) ($lead['customer_level'] ?? '')), 0, 20, 'UTF-8');
    $execSum = mb_substr(trim((string) ($rj['executive_summary'] ?? '')), 0, 2000, 'UTF-8');
    $fitReason = mb_substr(trim((string) ($rj['fit_reason'] ?? '')), 0, 1000, 'UTF-8');
    $revNote = mb_substr(trim((string) ($lead['review_note'] ?? '')), 0, 1000, 'UTF-8');
    $aiNote = mb_substr(trim((string) ($lead['ai_note'] ?? '')), 0, 2000, 'UTF-8');
    $dossierJson = json_encode($rj, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES) ?: '{}';
    $researchedAt = gz_res_utc((string) ($lead['researched_at'] ?? ($rj['researched_at'] ?? '')));

    erp_query(
        $db,
        "INSERT INTO customer_research_dossiers
         (customer_id, tokyo_lead_id, source_system, fit_grade, fit_score, customer_level,
          executive_summary, fit_reason, review_note, ai_note, dossier_json, pdf_file_id,
          image_count, researched_at, synced_at, created_at, updated_at)
         VALUES (?, ?, 'tokyo_agent', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, UTC_TIMESTAMP(6), UTC_TIMESTAMP(6), UTC_TIMESTAMP(6))
         ON DUPLICATE KEY UPDATE
           tokyo_lead_id=VALUES(tokyo_lead_id), fit_grade=VALUES(fit_grade), fit_score=VALUES(fit_score),
           customer_level=VALUES(customer_level), executive_summary=VALUES(executive_summary),
           fit_reason=VALUES(fit_reason), review_note=VALUES(review_note), ai_note=VALUES(ai_note),
           dossier_json=VALUES(dossier_json), pdf_file_id=VALUES(pdf_file_id), image_count=VALUES(image_count),
           researched_at=VALUES(researched_at), synced_at=UTC_TIMESTAMP(6), updated_at=UTC_TIMESTAMP(6)",
        [$customerId, $leadId ?: null, $fitGrade, $fitScore, $custLevel, $execSum, $fitReason, $revNote, $aiNote, $dossierJson, $pdfPublicId, $imgCount, $researchedAt]
    );

    if (gz_res_table_exists($db, 'customer_research_requests')) {
        $doneProg = json_encode([
            'step' => 6,
            'total_steps' => 6,
            'stage_short' => '已完成',
            'stage' => '背调报告、PDF 与图片已同步入库',
            'pct' => 100,
        ], JSON_UNESCAPED_UNICODE);
        erp_query(
            $db,
            "UPDATE customer_research_requests
             SET status='done', tokyo_lead_id=COALESCE(tokyo_lead_id, ?), progress_json=?,
                 error_message='', completed_at=UTC_TIMESTAMP(6), updated_at=UTC_TIMESTAMP(6)
             WHERE customer_id=? AND status IN ('queued','dispatched','running')",
            [$leadId ?: null, $doneProg, $customerId]
        );
    }

    return ['dossier_saved' => true, 'pdf' => ($pdfPublicId !== null), 'images' => $imgCount];
}
