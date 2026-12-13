<?php
declare(strict_types=1);

/**
 * Guangzhou ERP Stage 6 authorized email delivery, status reconciliation,
 * and idempotent CRM/Quotation follow-up writeback handlers.
 */

use Artdon\Centers\Base\AccessContext;
use Artdon\Centers\Mail\MailConfig;
use Artdon\Centers\Mail\MailDelivery;
use Artdon\Centers\Mail\MailDeliveryStatus;
use Artdon\Centers\Mail\MailUploadService;

function bridge_mail_resolve_customer(PDO $db, array $body): ?array
{
    $cid = (int) ($body['customer_id'] ?? 0);
    if ($cid > 0) {
        $r = \erp_query($db, "SELECT id, code, name FROM customers WHERE id=? AND deleted_at IS NULL AND status='active' LIMIT 1", [$cid])->fetch(PDO::FETCH_ASSOC);
        if ($r) {
            return $r;
        }
    }
    foreach (array_values(array_unique(array_filter([trim((string) ($body['customer_code'] ?? '')), trim((string) ($body['customer_name'] ?? ''))]))) as $key) {
        $r = \erp_query(
            $db,
            "SELECT id, code, name FROM customers WHERE deleted_at IS NULL AND status='active'
             AND (lower(code)=lower(?) OR lower(name)=lower(?) OR lower(COALESCE(name_en,''))=lower(?)) LIMIT 1",
            [$key, $key, $key]
        )->fetch(PDO::FETCH_ASSOC);
        if ($r) {
            return $r;
        }
    }
    return null;
}

function bridge_mail_accounts(PDO $db, array $actor): array
{
    $cfg = new MailConfig();
    return [
        'ok' => true,
        'actor' => (string) ($actor['username'] ?? ''),
        'accounts' => $cfg->accounts($actor),
    ];
}

function bridge_mail_write_links(PDO $db, array $actor, array $payload): array
{
    $emailTaskId = trim((string) ($payload['email_task_id'] ?? ''));
    if ($emailTaskId === '' || strlen($emailTaskId) > 80) {
        throw new \ErpInputError('缺少有效的 email_task_id。', 422);
    }
    $reqKey = 'wfmail-' . substr(hash('sha256', $emailTaskId), 0, 24);
    $customer = bridge_mail_resolve_customer($db, $payload);
    $custId = $customer ? (int) $customer['id'] : ((int) ($payload['customer_id'] ?? 0) ?: null);

    $gzQuoteId = trim((string) ($payload['gz_quote_id'] ?? $payload['quote_id'] ?? ''));
    $validQuoteUuid = (bool) preg_match('/\A[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}\z/i', $gzQuoteId);
    $quoteUuid = $validQuoteUuid ? strtolower($gzQuoteId) : null;
    $quoteNo = trim((string) ($payload['quote_number'] ?? ''));

    $state = trim((string) ($payload['state'] ?? 'sent'));
    $subject = trim((string) ($payload['subject'] ?? 'AI Quotation Email'));
    $to = trim((string) ($payload['to'] ?? ''));
    $cc = trim((string) ($payload['cc'] ?? ''));
    $senderEmail = trim((string) ($payload['sender_email'] ?? ''));
    $accountId = trim((string) ($payload['account_id'] ?? ''));
    $intentId = trim((string) ($payload['gz_intent_id'] ?? $payload['intent_id'] ?? ''));
    $messageId = trim((string) ($payload['message_id'] ?? ''));
    $receipt = trim((string) ($payload['provider_receipt'] ?? ''));
    $copyState = trim((string) ($payload['sent_copy_state'] ?? ''));
    $followupNext = trim((string) ($payload['followup_suggestion'] ?? ''));
    $bodyPreview = mb_substr(trim((string) ($payload['body_preview'] ?? $payload['body_text'] ?? '')), 0, 900);
    $attNames = is_array($payload['attachment_names'] ?? null) ? array_values($payload['attachment_names']) : [];
    $actorId = (int) ($actor['id'] ?? 0) ?: null;

    $cfId = \erp_query($db, 'SELECT id FROM customer_followups WHERE request_key=? LIMIT 1', [$reqKey])->fetchColumn();
    $cfExisted = (bool) $cfId;
    if (!$cfId && $custId) {
        $summary = mb_substr('[AI报价邮件] ' . ($quoteNo ? $quoteNo . ' · ' : '') . $subject . ($to ? ' -> ' . $to : ''), 0, 250);
        $detail = mb_substr(
            "状态: {$state} | 邮箱: {$senderEmail} ({$accountId}) | 副本: {$copyState}\n"
            . "Message-ID: {$messageId}\nIntent-ID: {$intentId}\n"
            . ($attNames ? '附件: ' . implode(', ', $attNames) . "\n" : '')
            . ($bodyPreview !== '' ? "--- 邮件摘要 ---\n{$bodyPreview}" : ''),
            0,
            1950
        );
        \erp_query(
            $db,
            "INSERT INTO customer_followups
             (customer_id, author_user_id, channel, summary, detail, quote_id, follow_source, request_key, next_action, happened_at, created_at)
             VALUES (?, ?, 'email', ?, ?, ?, 'quote', ?, ?, UTC_TIMESTAMP(6), UTC_TIMESTAMP(6))",
            [$custId, $actorId, $summary, $detail, $quoteUuid, $reqKey, mb_substr($followupNext, 0, 250)]
        );
        $cfId = (int) $db->lastInsertId();
    } else {
        $cfId = $cfId ? (int) $cfId : null;
    }

    $qfId = null;
    $qfExisted = false;
    if ($quoteUuid !== null) {
        $pattern = '%"email_task_id":"' . $emailTaskId . '"%';
        $existingQf = \erp_query(
            $db,
            'SELECT id FROM quote_followups WHERE quote_id=? AND deleted_at IS NULL AND data_json LIKE ? LIMIT 1',
            [$quoteUuid, $pattern]
        )->fetchColumn();
        if ($existingQf) {
            $qfId = (int) $existingQf;
            $qfExisted = true;
        } else {
            $resultTag = $state === 'sent' ? 'mail_sent' : ($state === 'unknown' ? 'mail_unknown' : 'mail_failed');
            $content = mb_substr("主题: {$subject}\n收件人: {$to}\n发送邮箱: {$senderEmail}\n状态: {$state} | Intent: {$intentId}", 0, 1950);
            $dataJson = json_encode([
                'email_task_id' => $emailTaskId,
                'gz_intent_id' => $intentId,
                'message_id' => $messageId,
                'provider_receipt' => $receipt,
                'sent_copy_state' => $copyState,
                'account_id' => $accountId,
                'sender_email' => $senderEmail,
                'to' => $to,
                'cc' => $cc,
                'subject' => $subject,
                'attachments' => $attNames,
                'status' => $state,
                'synced_at' => gmdate('c'),
            ], JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES);
            \erp_query(
                $db,
                "INSERT INTO quote_followups
                 (quote_id, quote_no, customer_id, mode, channel, contacted_at, result, content, next_plan, customer_replied, created_by, data_json, created_at)
                 VALUES (?, ?, ?, 'ai_agent', 'email', UTC_TIMESTAMP(6), ?, ?, ?, 0, ?, ?, UTC_TIMESTAMP(6))",
                [$quoteUuid, $quoteNo ?: null, $custId, $resultTag, $content, mb_substr($followupNext, 0, 1000), $actorId, $dataJson]
            );
            $qfId = (int) $db->lastInsertId();
        }
        if ($state === 'sent' && $custId) {
            \erp_query(
                $db,
                "INSERT INTO customer_quote_follow (quote_id, customer_id, stage, revision, version, updated_by, updated_at)
                 VALUES (?, ?, 'sent', 1, 1, ?, UTC_TIMESTAMP(6))
                 ON DUPLICATE KEY UPDATE stage=IF(stage='unsent','sent',stage), updated_by=VALUES(updated_by), updated_at=UTC_TIMESTAMP(6)",
                [$quoteUuid, $custId, $actorId ?: 11]
            );
        }
    }

    return [
        'request_key' => $reqKey,
        'customer_followup_id' => $cfId,
        'quote_followup_id' => $qfId,
        'idempotent_replay' => ($cfExisted || $qfExisted),
    ];
}

function bridge_mail_send(PDO $db, array $rawUser, array $body): array
{
    $emailTaskId = trim((string) ($body['email_task_id'] ?? ''));
    if (!preg_match('/\A[a-zA-Z0-9_-]{16,80}\z/', $emailTaskId)) {
        throw new \ErpInputError('email_task_id 必须为 16-80 位字母/数字/下划线/短横线。', 422);
    }
    $accountId = trim((string) ($body['account_id'] ?? ''));
    $to = trim((string) ($body['to'] ?? ''));
    $subject = trim((string) ($body['subject'] ?? ''));
    if ($accountId === '' || $to === '' || $subject === '') {
        throw new \ErpInputError('account_id、to、subject 不能为空。', 422);
    }

    $ctx = \erp_context();
    $config = new MailConfig();

    // Phase 1 (transactional): authorize mailbox, enforce idempotency, store attachments & prepare send intent
    $prep = AccessContext::run($db, $rawUser, static function (array $actor) use ($db, $config, $body, $emailTaskId, $accountId, $to, $subject, $ctx): array {
        $account = $config->account($actor, $accountId, 'send');
        $intentId = hash('sha256', (string) $actor['id'] . ':' . $emailTaskId);
        $old = \erp_query(
            $db,
            'SELECT id, state, message_id, provider_receipt, sent_copy_state FROM mail_send_intents WHERE id=? AND user_id=? FOR UPDATE',
            [$intentId, (int) $actor['id']]
        )->fetch(PDO::FETCH_ASSOC);

        if ($old) {
            $st = (string) $old['state'];
            if ($st === 'sent') {
                $links = bridge_mail_write_links($db, $actor, $body + [
                    'state' => 'sent', 'gz_intent_id' => $intentId, 'message_id' => (string) $old['message_id'],
                    'provider_receipt' => (string) $old['provider_receipt'], 'sent_copy_state' => (string) $old['sent_copy_state'],
                    'sender_email' => (string) $account['email_address'],
                ]);
                return ['action' => 'done', 'result' => [
                    'ok' => true, 'idempotent_replay' => true, 'gz_intent_id' => $intentId, 'state' => 'sent',
                    'message_id' => (string) $old['message_id'], 'provider_receipt' => (string) $old['provider_receipt'],
                    'sent_copy_state' => (string) $old['sent_copy_state'], 'sender_email' => (string) $account['email_address'], 'links' => $links,
                ]];
            }
            if (in_array($st, ['sending', 'unknown'], true)) {
                return ['action' => 'done', 'result' => [
                    'ok' => false, 'ambiguous' => true, 'idempotent_replay' => true, 'gz_intent_id' => $intentId,
                    'state' => $st, 'message_id' => (string) $old['message_id'],
                    'detail' => '发送状态尚待核对（' . $st . '），请先查询实际状态，禁止盲目重发。',
                ]];
            }
            if ($st !== 'queued') {
                return ['action' => 'done', 'result' => [
                    'ok' => false, 'ambiguous' => false, 'idempotent_replay' => true, 'gz_intent_id' => $intentId,
                    'state' => $st, 'message_id' => (string) $old['message_id'],
                    'detail' => '该发送任务已记录终态（' . $st . '），不能直接用同任务号重发。',
                ]];
            }
            return ['action' => 'deliver', 'intent_id' => $intentId, 'sender_email' => (string) $account['email_address']];
        }

        $uploadIds = [];
        $attNames = [];
        $rawAtts = is_array($body['attachments'] ?? null) ? array_slice($body['attachments'], 0, 10) : [];
        foreach ($rawAtts as $att) {
            if (!is_array($att)) {
                continue;
            }
            $name = trim((string) ($att['name'] ?? 'attachment.bin'));
            $b64 = (string) ($att['data_base64'] ?? '');
            $expectedSha = strtolower(trim((string) ($att['sha256'] ?? '')));
            $bytes = base64_decode($b64, true);
            if (!is_string($bytes) || $bytes === '') {
                throw new \ErpInputError("附件 {$name} 内容无效。", 422);
            }
            if ($expectedSha !== '' && !hash_equals($expectedSha, hash('sha256', $bytes))) {
                throw new \ErpInputError("附件 {$name} SHA-256 校验失败，已拦截发送。", 422);
            }
            $uploaded = MailUploadService::upload($db, $config, $actor, [
                'accountId' => $accountId,
                'name' => $name,
                'inline' => false,
                'dataBase64' => $b64,
            ], [], $ctx);
            $uploadIds[] = (string) $uploaded['record']['id'];
            $attNames[] = $name;
        }

        MailDelivery::prepare($db, $config, $actor, [
            'op' => 'send.now',
            'request_id' => $emailTaskId,
            'expected_version' => 0,
            'payload' => [
                'accountId' => $accountId,
                'to' => $to,
                'cc' => (string) ($body['cc'] ?? ''),
                'bcc' => (string) ($body['bcc'] ?? ''),
                'subject' => $subject,
                'bodyText' => (string) ($body['body_text'] ?? ''),
                'bodyHtml' => (string) ($body['body_html'] ?? ''),
                'attachments' => $uploadIds,
                'mode' => 'new',
            ],
        ], $ctx);

        return [
            'action' => 'deliver',
            'intent_id' => $intentId,
            'sender_email' => (string) $account['email_address'],
            'attachment_names' => $attNames,
        ];
    });

    if ($prep['action'] === 'done') {
        return $prep['result'];
    }

    // Phase 2 (non-transactional): MailDelivery::deliver acquires lease & sends via authorized SMTP + IMAP copy
    $intentId = (string) $prep['intent_id'];
    $senderEmail = (string) ($prep['sender_email'] ?? '');
    $deliverErr = '';
    try {
        MailDelivery::deliver($db, $config, $rawUser, $intentId, $ctx);
    } catch (\ErpInputError $e) {
        $deliverErr = $e->getMessage();
    }

    // Phase 3 (transactional): read authoritative delivery state & write back CRM + Quote follow-up links
    return AccessContext::run($db, $rawUser, static function (array $actor) use ($db, $config, $intentId, $senderEmail, $prep, $body, $deliverErr): array {
        $status = MailDeliveryStatus::read($db, $config->refresh(), $actor, $intentId);
        $state = (string) ($status['state'] ?? 'unknown');
        $ok = ($state === 'sent');
        $attNames = $prep['attachment_names'] ?? ($body['attachment_names'] ?? []);
        $links = bridge_mail_write_links($db, $actor, $body + [
            'state' => $state,
            'gz_intent_id' => $intentId,
            'message_id' => (string) ($status['messageId'] ?? ''),
            'provider_receipt' => (string) ($status['receipt'] ?? ''),
            'sent_copy_state' => (string) ($status['sentCopyState'] ?? ''),
            'sender_email' => $senderEmail,
            'attachment_names' => $attNames,
        ]);
        return [
            'ok' => $ok,
            'ambiguous' => in_array($state, ['sending', 'unknown'], true),
            'idempotent_replay' => false,
            'gz_intent_id' => $intentId,
            'state' => $state,
            'message_id' => (string) ($status['messageId'] ?? ''),
            'provider_receipt' => (string) ($status['receipt'] ?? ''),
            'sent_copy_state' => (string) ($status['sentCopyState'] ?? ''),
            'sender_email' => $senderEmail,
            'detail' => $deliverErr !== '' ? $deliverErr : (string) ($status['message'] ?? ''),
            'links' => $links,
        ];
    });
}

function bridge_mail_status(PDO $db, array $actor, string $intentId): array
{
    $cfg = new MailConfig();
    $status = MailDeliveryStatus::read($db, $cfg, $actor, $intentId);
    return ['ok' => true, 'status' => $status];
}

function bridge_mail_record_sync(PDO $db, array $actor, array $body): array
{
    $links = bridge_mail_write_links($db, $actor, $body);
    $intentId = trim((string) ($body['gz_intent_id'] ?? ''));
    $mailState = '';
    $copyState = '';
    if ($intentId !== '' && preg_match('/\A[a-f0-9]{64}\z/', $intentId)) {
        $row = \erp_query($db, 'SELECT state, sent_copy_state FROM mail_send_intents WHERE id=? AND user_id=? LIMIT 1', [$intentId, (int) $actor['id']])->fetch(PDO::FETCH_ASSOC);
        if ($row) {
            $mailState = (string) $row['state'];
            $copyState = (string) $row['sent_copy_state'];
        }
    }
    return ['ok' => true, 'mail_state' => $mailState, 'sent_copy_state' => $copyState] + $links;
}
