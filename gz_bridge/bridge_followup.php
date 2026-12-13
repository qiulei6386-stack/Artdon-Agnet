<?php
declare(strict_types=1);

/**
 * Guangzhou ERP Stage 7 authorized inbox reader & 4-table CRM / Quote Follow-up / Dispatch writeback.
 */

function bridge_mail_inbox(PDO $db, array $actor, array $query): array
{
    $cfg = new \Artdon\Centers\Mail\MailConfig();
    $allowed = $cfg->accounts($actor);
    if (!$allowed) {
        return ['ok' => true, 'actor' => (string) ($actor['username'] ?? ''), 'accounts' => [], 'items' => []];
    }
    $allowedIds = array_values(array_map(static fn($a) => (string) $a['id'], $allowed));
    $filterAcc = trim((string) ($query['account_id'] ?? ''));
    if ($filterAcc !== '') {
        if (!in_array($filterAcc, $allowedIds, true)) {
            throw new \ErpInputError('没有权限读取指定邮箱的收件箱。', 403);
        }
        $targetAccs = [$filterAcc];
    } else {
        $targetAccs = $allowedIds;
    }

    $limit = max(1, min(50, (int) ($query['limit'] ?? 20)));
    $q = trim((string) ($query['q'] ?? ''));
    $since = trim((string) ($query['since'] ?? ''));
    $accPlaceholders = implode(',', array_fill(0, count($targetAccs), '?'));
    $params = $targetAccs;
    $where = "ia.account_id IN ({$accPlaceholders}) AND m.present=1 AND LOWER(f.provider_folder)='inbox'";
    if ($since !== '') {
        try {
            $dt = (new \DateTimeImmutable($since))->setTimezone(new \DateTimeZone('UTC'))->format('Y-m-d H:i:s');
            $where .= ' AND m.internal_at >= ?';
            $params[] = $dt;
        } catch (\Throwable $e) {
            // Ignore malformed filter
        }
    }
    if ($q !== '') {
        $like = '%' . $q . '%';
        $where .= ' AND (m.subject LIKE ? OR m.from_address LIKE ? OR COALESCE(b.body_text,\'\') LIKE ?)';
        $params[] = $like;
        $params[] = $like;
        $params[] = $like;
    }

    $sql = "SELECT m.reference_hash, m.uid_validity, m.uid, m.subject, m.from_name, m.from_address,
                   m.to_value, m.message_id, m.internal_at, m.attachment_count, ia.account_id,
                   LEFT(COALESCE(b.body_text, ''), 4000) AS body_text
            FROM mail_index_messages m
            JOIN mail_index_folders f ON f.id=m.folder_key AND f.uid_validity=m.uid_validity
            JOIN mail_index_accounts ia ON ia.id=f.account_key
            LEFT JOIN mail_index_bodies b ON b.folder_key=m.folder_key AND b.uid_validity=m.uid_validity AND b.uid=m.uid
            WHERE {$where}
            ORDER BY m.internal_at DESC, m.uid DESC
            LIMIT {$limit}";
    $rows = \erp_query($db, $sql, $params)->fetchAll(PDO::FETCH_ASSOC);
    return [
        'ok' => true,
        'actor' => (string) ($actor['username'] ?? ''),
        'accounts' => $allowed,
        'items' => array_map(static fn($r) => [
            'reference_hash' => (string) $r['reference_hash'],
            'account_id' => (string) $r['account_id'],
            'uid' => (int) $r['uid'],
            'subject' => (string) $r['subject'],
            'from_name' => (string) $r['from_name'],
            'from_address' => (string) $r['from_address'],
            'to_value' => (string) $r['to_value'],
            'message_id' => (string) $r['message_id'],
            'internal_at' => (string) ($r['internal_at'] ?? ''),
            'attachment_count' => (int) ($r['attachment_count'] ?? 0),
            'body_text' => (string) ($r['body_text'] ?? ''),
        ], $rows),
    ];
}

function bridge_followup_mysql_dt(?string $raw): ?string
{
    $s = trim((string) ($raw ?? ''));
    if ($s === '') {
        return null;
    }
    try {
        return (new \DateTimeImmutable($s))->setTimezone(new \DateTimeZone('UTC'))->format('Y-m-d H:i:s');
    } catch (\Throwable $e) {
        return null;
    }
}

function bridge_followup_sync(PDO $db, array $actor, array $body): array
{
    $uid = trim((string) ($body['followup_uid'] ?? ''));
    if ($uid === '' || strlen($uid) > 64) {
        throw new \ErpInputError('缺少有效的 followup_uid。', 422);
    }
    $replyType = trim((string) ($body['reply_type'] ?? 'general_inquiry'));
    $stage = trim((string) ($body['quote_stage'] ?? 'talking'));
    if (!in_array($stage, ['unsent', 'sent', 'talking', 'hold', 'won', 'lost'], true)) {
        $stage = 'talking';
    }
    $summary = mb_substr(trim((string) ($body['summary'] ?? '')), 0, 250);
    if ($summary === '') {
        $summary = "[AI跟进] {$replyType}";
    }

    $customer = bridge_resolve_quote_customer($db, $body);
    $custId = $customer ? (int) $customer['id'] : ((int) ($body['customer_id'] ?? 0) ?: null);
    $ownerId = ($customer && !empty($customer['owner_user_id'])) ? (int) $customer['owner_user_id'] : ((int) ($actor['id'] ?? 0) ?: null);
    $actorId = (int) ($actor['id'] ?? 0) ?: 11;

    $gzQuoteId = trim((string) ($body['gz_quote_id'] ?? ''));
    $validUuid = (bool) preg_match('/\A[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}\z/i', $gzQuoteId);
    $quoteUuid = $validUuid ? strtolower($gzQuoteId) : null;
    $quoteNo = trim((string) ($body['quote_number'] ?? ''));
    $quoteRev = max(1, (int) ($body['quote_revision'] ?? 1));

    $nextAction = mb_substr(trim((string) ($body['next_action'] ?? '跟进客户回复')), 0, 250);
    $nextAtUtc = bridge_followup_mysql_dt($body['next_followup_at'] ?? null);
    $reason = mb_substr(trim((string) ($body['reason'] ?? '')), 0, 250);
    $priority = trim((string) ($body['priority'] ?? '普通'));
    if (!in_array($priority, ['普通', '高', '紧急'], true)) {
        $priority = '普通';
    }
    $detail = mb_substr(trim((string) ($body['detail'] ?? '')), 0, 1950);
    $createTask = array_key_exists('create_task', $body) ? (bool) $body['create_task'] : true;
    $reqKey = 'wffu-' . substr(hash('sha256', $uid), 0, 24);

    // 1) crm_tasks (dispatch todo) idempotent create
    $taskId = null;
    $taskExisted = false;
    if ($createTask && $custId) {
        $candTaskId = substr(hash('sha256', 'wffu_task:' . $uid), 0, 32);
        $existsTask = \erp_query($db, 'SELECT id FROM crm_tasks WHERE id=? LIMIT 1', [$candTaskId])->fetchColumn();
        if ($existsTask) {
            $taskId = (string) $existsTask;
            $taskExisted = true;
        } else {
            $srcId = $quoteUuid ?: ('wf-' . substr(hash('sha256', $uid), 0, 24));
            $actionKey = 'ai_' . substr(hash('sha256', $uid), 0, 16);
            $dueObj = $nextAtUtc
                ? new \DateTimeImmutable($nextAtUtc, new \DateTimeZone('UTC'))
                : (new \DateTimeImmutable('now', new \DateTimeZone('UTC')))->modify('+1 day');
            $dueUtcIso = $dueObj->format('Y-m-d\TH:i:s\Z');
            $dueLocal = $dueObj->setTimezone(new \DateTimeZone('Asia/Shanghai'))->format('Y-m-d\TH:i');
            $contentJson = json_encode([
                'type' => 'followup',
                'title' => mb_substr(($quoteNo ? "{$quoteNo} " : '') . ($body['task_title'] ?? $summary), 0, 100),
                'result' => '',
                'status' => '进行中',
                'dueAtUTC' => $dueUtcIso,
                'dueLocal' => $dueLocal,
                'expected' => $nextAction,
                'priority' => $priority,
                'timeZone' => 'Asia/Shanghai',
                'department' => '',
                'nextCheckAt' => '',
                'commitmentAt' => $dueLocal,
                'requirements' => mb_substr($detail ?: $summary, 0, 500),
                'resultVersion' => 0,
            ], JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES);
            \erp_query(
                $db,
                "INSERT INTO crm_tasks
                 (id, customer_id, owner_user_id, initiator_user_id, reviewer_user_id, source_type, source_id, action_key, version, content_json, created_at, updated_at)
                 VALUES (?, ?, ?, ?, NULL, 'quote_follow', ?, ?, 1, ?, UTC_TIMESTAMP(6), UTC_TIMESTAMP(6))",
                [$candTaskId, $custId, $ownerId, $actorId, $srcId, $actionKey, $contentJson]
            );
            $taskId = $candTaskId;
        }
    }

    // 2) customer_quote_follow (primary stage table per quote_id)
    $cqfSynced = false;
    if ($quoteUuid !== null && $custId) {
        \erp_query(
            $db,
            "INSERT INTO customer_quote_follow
             (quote_id, customer_id, stage, revision, reason, partial_ref, task_id, version, updated_by, updated_at)
             VALUES (?, ?, ?, ?, ?, NULL, ?, 1, ?, UTC_TIMESTAMP(6))
             ON DUPLICATE KEY UPDATE
               stage = VALUES(stage),
               revision = GREATEST(revision, VALUES(revision)),
               reason = COALESCE(NULLIF(VALUES(reason), ''), reason),
               task_id = COALESCE(VALUES(task_id), task_id),
               version = version + 1,
               updated_by = VALUES(updated_by),
               updated_at = UTC_TIMESTAMP(6)",
            [$quoteUuid, $custId, $stage, $quoteRev, $reason ?: null, $taskId, $actorId]
        );
        $cqfSynced = true;
    }

    // 3) quote_followups (quote follow-up timeline log)
    $qfId = null;
    $qfExisted = false;
    if ($quoteUuid !== null) {
        $pattern = '%"followup_uid":"' . $uid . '"%';
        $existingQf = \erp_query(
            $db,
            'SELECT id FROM quote_followups WHERE quote_id=? AND deleted_at IS NULL AND data_json LIKE ? LIMIT 1',
            [$quoteUuid, $pattern]
        )->fetchColumn();
        if ($existingQf) {
            $qfId = (int) $existingQf;
            $qfExisted = true;
        } else {
            $dataJson = json_encode([
                'followup_uid' => $uid,
                'reply_type' => $replyType,
                'quote_stage' => $stage,
                'triggered_action' => (string) ($body['triggered_action'] ?? 'none'),
                'source_message_ref' => (string) ($body['source_message_ref'] ?? ''),
                'from_email' => (string) ($body['from_email'] ?? ''),
                'crm_task_id' => $taskId,
                'synced_at' => gmdate('c'),
            ], JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES);
            \erp_query(
                $db,
                "INSERT INTO quote_followups
                 (quote_id, quote_no, customer_id, mode, channel, contacted_at, result, content, next_plan, next_followup_at, customer_replied, created_by, data_json, created_at)
                 VALUES (?, ?, ?, 'ai_agent', 'email', UTC_TIMESTAMP(6), ?, ?, ?, ?, 1, ?, ?, UTC_TIMESTAMP(6))",
                [$quoteUuid, $quoteNo ?: null, $custId, mb_substr($replyType, 0, 250), $detail ?: $summary, mb_substr($nextAction, 0, 1000), $nextAtUtc, $actorId, $dataJson]
            );
            $qfId = (int) $db->lastInsertId();
        }
    }

    // 4) customer_followups (CRM customer follow-up record)
    $cfId = \erp_query($db, 'SELECT id FROM customer_followups WHERE request_key=? LIMIT 1', [$reqKey])->fetchColumn();
    $cfExisted = (bool) $cfId;
    if (!$cfId && $custId) {
        \erp_query(
            $db,
            "INSERT INTO customer_followups
             (customer_id, author_user_id, channel, summary, detail, quote_id, quote_revision, quote_stage, follow_source, request_key, next_action, next_at, happened_at, created_at)
             VALUES (?, ?, 'email', ?, ?, ?, ?, ?, 'quote', ?, ?, ?, UTC_TIMESTAMP(6), UTC_TIMESTAMP(6))",
            [$custId, $actorId, $summary, $detail, $quoteUuid, $quoteUuid ? $quoteRev : null, $quoteUuid ? $stage : null, $reqKey, $nextAction, $nextAtUtc]
        );
        $cfId = (int) $db->lastInsertId();
    } else {
        $cfId = $cfId ? (int) $cfId : null;
    }

    return [
        'ok' => true,
        'idempotent_replay' => ($taskExisted || $qfExisted || $cfExisted),
        'quote_stage' => $stage,
        'customer_quote_follow_synced' => $cqfSynced,
        'customer_followup_id' => $cfId,
        'quote_followup_id' => $qfId,
        'crm_task_id' => $taskId,
        'request_key' => $reqKey,
    ];
}

function bridge_followup_verify(PDO $db, array $actor, string $gzQuoteId): array
{
    $qid = strtolower(trim($gzQuoteId));
    if (!preg_match('/\A[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}\z/', $qid)) {
        throw new \ErpInputError('gz_quote_id 格式无效。', 422);
    }
    $qf = \erp_query($db, 'SELECT * FROM customer_quote_follow WHERE quote_id=? LIMIT 1', [$qid])->fetch(PDO::FETCH_ASSOC);
    $qList = \erp_query($db, 'SELECT id, quote_no, customer_id, mode, channel, result, next_plan, next_followup_at, customer_replied, created_at FROM quote_followups WHERE quote_id=? AND deleted_at IS NULL ORDER BY id DESC LIMIT 10', [$qid])->fetchAll(PDO::FETCH_ASSOC);
    $cList = \erp_query($db, 'SELECT id, customer_id, channel, summary, quote_stage, follow_source, request_key, next_action, next_at, created_at FROM customer_followups WHERE quote_id=? ORDER BY id DESC LIMIT 10', [$qid])->fetchAll(PDO::FETCH_ASSOC);
    $tList = \erp_query($db, 'SELECT id, customer_id, owner_user_id, source_type, source_id, action_key, content_json, created_at FROM crm_tasks WHERE source_id=? ORDER BY created_at DESC LIMIT 10', [$qid])->fetchAll(PDO::FETCH_ASSOC);
    return [
        'ok' => true,
        'quote_id' => $qid,
        'quote_follow' => $qf ?: null,
        'quote_followups' => $qList,
        'customer_followups' => $cList,
        'crm_tasks' => $tList,
    ];
}
