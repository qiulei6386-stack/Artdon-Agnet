<?php
declare(strict_types=1);

if (PHP_SAPI !== 'cli') exit(1);
require_once '/www/server/artdon_runtime/new_erp/services/customer/current/service/bootstrap.php';

$mode = $argv[1] ?? 'list';
$db = erp_db();

$hasReq = (bool) erp_query(
    $db,
    "SELECT 1 FROM information_schema.tables WHERE table_schema=DATABASE() AND table_name='customer_research_requests' LIMIT 1"
)->fetchColumn();

if (!$hasReq) {
    echo json_encode($mode === 'list' ? ['ready' => false, 'queued' => [], 'running' => []] : ['ok' => false, 'skipped' => 'table_missing']) . "\n";
    exit(0);
}

if ($mode === 'list') {
    // Auto-fail requests stuck in dispatched/running over 20 minutes
    erp_query(
        $db,
        "UPDATE customer_research_requests
         SET status='failed', error_message='背调任务超时（超过20分钟），请重试', completed_at=UTC_TIMESTAMP(6), updated_at=UTC_TIMESTAMP(6)
         WHERE status IN ('dispatched','running') AND COALESCE(dispatched_at, requested_at) < DATE_SUB(UTC_TIMESTAMP(6), INTERVAL 20 MINUTE)"
    );
    $queued = erp_query(
        $db,
        "SELECT r.id, r.public_id, r.customer_id, r.note, r.payload_json, r.requested_at
         FROM customer_research_requests r
         WHERE r.status = 'queued'
         ORDER BY r.id ASC LIMIT 10"
    )->fetchAll(PDO::FETCH_ASSOC);
    foreach ($queued as &$q) {
        $p = json_decode((string) ($q['payload_json'] ?? '{}'), true);
        $q['payload'] = is_array($p) ? $p : [];
        unset($q['payload_json']);
    }
    unset($q);

    $running = erp_query(
        $db,
        "SELECT r.id, r.public_id, r.customer_id, r.tokyo_lead_id, r.status, r.requested_at
         FROM customer_research_requests r
         WHERE r.status IN ('dispatched','running')
         ORDER BY r.id ASC LIMIT 20"
    )->fetchAll(PDO::FETCH_ASSOC);

    echo json_encode(['ready' => true, 'queued' => $queued, 'running' => $running], JSON_UNESCAPED_UNICODE) . "\n";
    exit(0);
}

if ($mode === 'update') {
    $raw = stream_get_contents(STDIN);
    $in = json_decode($raw ?: '', true);
    if (!is_array($in) || empty($in['id'])) {
        fwrite(STDERR, "Invalid update payload\n");
        exit(2);
    }
    $id = (int) $in['id'];
    $status = (string) ($in['status'] ?? '');
    if (!in_array($status, ['queued', 'dispatched', 'running', 'done', 'failed'], true)) {
        fwrite(STDERR, "Invalid status\n");
        exit(2);
    }
    $row = erp_query($db, "SELECT id, customer_id, status, tokyo_lead_id, requested_at FROM customer_research_requests WHERE id=? LIMIT 1", [$id])->fetch(PDO::FETCH_ASSOC);
    if (!$row) {
        echo json_encode(['ok' => false, 'reason' => 'not_found']) . "\n";
        exit(0);
    }

    if (!empty($in['complete_if_synced'])) {
        $hasDossier = (bool) erp_query(
            $db,
            "SELECT 1 FROM information_schema.tables WHERE table_schema=DATABASE() AND table_name='customer_research_dossiers' LIMIT 1"
        )->fetchColumn();
        if ($hasDossier) {
            $synced = (bool) erp_query(
                $db,
                "SELECT 1 FROM customer_research_dossiers WHERE customer_id=? AND synced_at >= ? LIMIT 1",
                [(int) $row['customer_id'], $row['requested_at']]
            )->fetchColumn();
            if (!$synced) {
                echo json_encode(['ok' => true, 'status' => $row['status'], 'waiting_outbox' => true]) . "\n";
                exit(0);
            }
        }
    }

    $tokyoId = isset($in['tokyo_lead_id']) && is_numeric($in['tokyo_lead_id']) ? (int) $in['tokyo_lead_id'] : ($row['tokyo_lead_id'] !== null ? (int) $row['tokyo_lead_id'] : null);
    $progJson = null;
    if (isset($in['progress_json']) && is_array($in['progress_json'])) {
        $progJson = json_encode($in['progress_json'], JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES);
    }
    $errMsg = mb_substr(trim((string) ($in['error_message'] ?? '')), 0, 500, 'UTF-8');

    erp_query(
        $db,
        "UPDATE customer_research_requests
         SET status = ?,
             tokyo_lead_id = COALESCE(?, tokyo_lead_id),
             progress_json = COALESCE(?, progress_json),
             error_message = CASE WHEN ? = 'failed' THEN ? WHEN ? = 'done' THEN '' ELSE error_message END,
             dispatched_at = CASE WHEN ? IN ('dispatched','running') AND dispatched_at IS NULL THEN UTC_TIMESTAMP(6) ELSE dispatched_at END,
             completed_at = CASE WHEN ? IN ('done','failed') THEN UTC_TIMESTAMP(6) ELSE completed_at END,
             updated_at = UTC_TIMESTAMP(6)
         WHERE id = ?",
        [$status, $tokyoId, $progJson, $status, $errMsg, $status, $status, $status, $id]
    );
    echo json_encode(['ok' => true, 'id' => $id, 'status' => $status]) . "\n";
    exit(0);
}

fwrite(STDERR, "Unknown mode\n");
exit(2);
