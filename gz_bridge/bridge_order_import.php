<?php
declare(strict_types=1);

/**
 * Guangzhou ERP Stage 8 operator-initiated one-click import from Tokyo-retained order packages.
 * Checks naming_models, queues uncoded items into quote_custom_products + quote_naming_handoffs,
 * and logs CRM/dispatch intake tasks without auto-creating BOMs or production work orders.
 */

function bridge_order_uuid4(): string
{
    $b = random_bytes(16);
    $b[6] = chr((ord($b[6]) & 0x0f) | 0x40);
    $b[8] = chr((ord($b[8]) & 0x3f) | 0x80);
    return vsprintf('%s%s-%s-%s-%s-%s%s%s', str_split(bin2hex($b), 4));
}

function bridge_order_one_click_import(PDO $db, array $actor, array $body): array
{
    $handoffUid = trim((string) ($body['handoff_uid'] ?? ''));
    if ($handoffUid === '' || strlen($handoffUid) > 64) {
        throw new \ErpInputError('缺少有效的 handoff_uid。', 422);
    }
    if (empty($body['gz_operator_confirmed'])) {
        throw new \ErpInputError('必须由广州操作员明确点击一键导入确认后才能写入产品建档/命名队列。', 403);
    }
    $confirmedBy = trim((string) ($body['confirmed_by'] ?? ''));
    if ($confirmedBy === '') {
        throw new \ErpInputError('正式订单尚未经人工确认，禁止提前导入命名/产品库。', 409);
    }
    $lines = is_array($body['lines'] ?? null) ? array_values($body['lines']) : [];
    if (!$lines) {
        throw new \ErpInputError('订单产品明细不能为空。', 422);
    }

    $customer = bridge_resolve_quote_customer($db, $body);
    $custId = $customer ? (int) $customer['id'] : ((int) ($body['customer_id'] ?? 0) ?: null);
    $ownerId = ($customer && !empty($customer['owner_user_id'])) ? (int) $customer['owner_user_id'] : ((int) ($actor['id'] ?? 11));
    $actorId = (int) ($actor['id'] ?? 11);

    $gzQuoteId = trim((string) ($body['gz_quote_id'] ?? ''));
    $validUuid = (bool) preg_match('/\A[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}\z/i', $gzQuoteId);
    $quoteUuid = $validUuid ? strtolower($gzQuoteId) : null;
    $quoteNo = trim((string) ($body['quote_number'] ?? ''));
    $poNumber = trim((string) ($body['po_number'] ?? ''));
    $currency = strtoupper(substr(trim((string) ($body['currency'] ?? 'USD')), 0, 3)) ?: 'USD';

    $existingModels = [];
    $createdCustom = [];
    $createdNaming = [];
    $replayCount = 0;

    foreach ($lines as $idx0 => $ln) {
        if (!is_array($ln)) {
            continue;
        }
        $idx = $idx0 + 1;
        $modelKey = trim((string) ($ln['supplier_model'] ?? $ln['model_code'] ?? ''));
        $prodName = mb_substr(trim((string) ($ln['product_name'] ?? "AI Quotation Item #{$idx}")), 0, 230);
        if ($modelKey !== '') {
            $nm = \erp_query(
                $db,
                "SELECT id, model_no, item_name, status FROM naming_models
                 WHERE (model_no <> '' AND lower(model_no)=lower(?)) OR (item_name <> '' AND lower(item_name)=lower(?)) LIMIT 1",
                [$modelKey, $modelKey]
            )->fetch(PDO::FETCH_ASSOC);
            if ($nm) {
                $existingModels[] = [
                    'line_no' => $idx,
                    'model_key' => $modelKey,
                    'naming_model_id' => (string) $nm['id'],
                    'model_no' => (string) ($nm['model_no'] ?? ''),
                    'status' => (string) ($nm['status'] ?? ''),
                ];
                continue;
            }
        }

        $cpReqId = 'wfoh-cp-' . substr(hash('sha256', $handoffUid . ':' . $idx), 0, 24);
        $cpId = \erp_query(
            $db,
            'SELECT id FROM quote_custom_products WHERE owner_user_id=? AND create_request_id=? LIMIT 1',
            [$actorId, $cpReqId]
        )->fetchColumn();

        $specText = trim((string) ($ln['customer_description'] ?? '')) ?: mb_substr(json_encode($ln['specs'] ?? [], JSON_UNESCAPED_UNICODE), 0, 1000);
        $qty = max(1, (int) ($ln['qty'] ?? 1));
        $unitPrice = round((float) ($ln['net_unit_price'] ?? $ln['unit_price_quote'] ?? 0), 4);
        $costAmt = round((float) ($ln['purchase_price'] ?? 0), 4);
        $costCur = strtoupper(substr(trim((string) ($ln['price_currency'] ?? 'CNY')), 0, 3)) ?: 'CNY';

        if (!$cpId) {
            $cpId = bridge_order_uuid4();
            $originSnap = json_encode([
                'handoff_uid' => $handoffUid,
                'quote_number' => $quoteNo,
                'po_number' => $poNumber,
                'line_no' => $idx,
                'supplier_code' => (string) ($ln['supplier_code'] ?? ''),
                'supplier_name' => (string) ($ln['supplier_name'] ?? ''),
                'source_doc_id' => (string) ($ln['source_doc_id'] ?? ''),
                'source_location' => (string) ($ln['source_location'] ?? ''),
            ], JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES);
            \erp_query(
                $db,
                "INSERT INTO quote_custom_products
                 (id, owner_user_id, customer_id, create_request_id, origin, origin_ref, origin_snapshot_json,
                  name, custom_model, specification, color, size, specs_json, unit, default_qty, unit_price,
                  price_currency, price_source, cost_status, cost_amount, cost_currency, cost_note, version, created_at, updated_at)
                 VALUES (?, ?, ?, ?, 'new', ?, ?, ?, ?, ?, '', '', ?, 'pcs', ?, ?, ?, ?, ?, ?, ?, ?, 1, UTC_TIMESTAMP(6), UTC_TIMESTAMP(6))",
                [
                    $cpId, $actorId, $custId, $cpReqId, mb_substr($quoteNo ?: $handoffUid, 0, 150), $originSnap,
                    $prodName, mb_substr($modelKey, 0, 95), $specText,
                    json_encode($ln['specs'] ?? [], JSON_UNESCAPED_UNICODE),
                    $qty, $unitPrice, $currency, mb_substr('AI Workflow Handoff ' . $handoffUid, 0, 490),
                    $costAmt > 0 ? 'confirmed' : 'pending', $costAmt > 0 ? $costAmt : null, $costAmt > 0 ? $costCur : '',
                    mb_substr((string) ($ln['supplier_name'] ?? ''), 0, 950),
                ]
            );
        } else {
            $cpId = (string) $cpId;
            $replayCount++;
        }
        $createdCustom[] = ['line_no' => $idx, 'product_id' => $cpId, 'model_key' => $modelKey, 'name' => $prodName];

        $nhReqId = 'wfoh-nh-' . substr(hash('sha256', $handoffUid . ':' . $idx), 0, 24);
        $nhKey = substr(hash('sha256', 'wfoh-nk:' . $handoffUid . ':' . $idx), 0, 40);
        $existingNh = \erp_query(
            $db,
            'SELECT id, status FROM quote_naming_handoffs WHERE naming_request_key=? LIMIT 1',
            [$nhKey]
        )->fetch(PDO::FETCH_ASSOC);

        if (!$existingNh) {
            $nhId = bridge_order_uuid4();
            $payloadObj = [
                'product' => [
                    'name' => $prodName,
                    'customModel' => $modelKey,
                    'specification' => $specText,
                    'unit' => 'pcs',
                    'defaultQty' => (string) $qty,
                    'unitPrice' => (string) $unitPrice,
                    'priceCurrency' => $currency,
                    'priceSource' => 'AI Order Handoff ' . ($quoteNo ?: $handoffUid),
                ],
                'orderHandoff' => [
                    'handoff_uid' => $handoffUid,
                    'gz_quote_id' => $quoteUuid,
                    'quote_number' => $quoteNo,
                    'po_number' => $poNumber,
                    'confirmed_by' => $confirmedBy,
                    'supplier_name' => (string) ($ln['supplier_name'] ?? ''),
                    'purchase_price' => $costAmt,
                    'purchase_currency' => $costCur,
                ],
                'origin' => 'new',
                'files' => [],
            ];
            $payloadStr = json_encode($payloadObj, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES);
            $reqHash = hash('sha256', $payloadStr);
            $simStr = json_encode(['shownModelIds' => [], 'choice' => ['action' => 'new']], JSON_UNESCAPED_UNICODE);
            \erp_query(
                $db,
                "INSERT INTO quote_naming_handoffs
                 (id, product_id, submitted_by, request_id, request_hash, naming_request_key, status, open_slot, payload_json, similar_json, created_at, updated_at)
                 VALUES (?, ?, ?, ?, ?, ?, 'pending', 1, ?, ?, UTC_TIMESTAMP(6), UTC_TIMESTAMP(6))",
                [$nhId, $cpId, $actorId, $nhReqId, $reqHash, $nhKey, $payloadStr, $simStr]
            );
            $nhStatus = 'pending';
        } else {
            $nhId = (string) $existingNh['id'];
            $nhStatus = (string) $existingNh['status'];
            $replayCount++;
        }
        $createdNaming[] = ['line_no' => $idx, 'handoff_id' => $nhId, 'product_id' => $cpId, 'status' => $nhStatus];
    }

    $taskId = null;
    if ($custId) {
        $candTask = substr(hash('sha256', 'wfoh_task:' . $handoffUid), 0, 32);
        $exTask = \erp_query($db, 'SELECT id FROM crm_tasks WHERE id=? LIMIT 1', [$candTask])->fetchColumn();
        if ($exTask) {
            $taskId = (string) $exTask;
            $replayCount++;
        } else {
            $dueObj = (new \DateTimeImmutable('now', new \DateTimeZone('UTC')))->modify('+1 day');
            $dueLocal = $dueObj->setTimezone(new \DateTimeZone('Asia/Shanghai'))->format('Y-m-d\TH:i');
            $tContent = json_encode([
                'type' => 'followup',
                'title' => mb_substr("[订单一键导入] {$quoteNo} " . ($poNumber ? "PO:{$poNumber}" : ''), 0, 100),
                'result' => '',
                'status' => '进行中',
                'dueAtUTC' => $dueObj->format('Y-m-d\TH:i:s\Z'),
                'dueLocal' => $dueLocal,
                'expected' => '广州 ERP 审核产品编码/命名建档，确认后按正式流程建立 BOM 与生产订单',
                'priority' => '高',
                'timeZone' => 'Asia/Shanghai',
                'department' => '',
                'nextCheckAt' => '',
                'commitmentAt' => $dueLocal,
                'requirements' => mb_substr("Handoff {$handoffUid} | 客户订单确认人:{$confirmedBy} | 新建待命名:" . count($createdNaming) . "款", 0, 500),
                'resultVersion' => 0,
            ], JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES);
            \erp_query(
                $db,
                "INSERT INTO crm_tasks
                 (id, customer_id, owner_user_id, initiator_user_id, reviewer_user_id, source_type, source_id, action_key, version, content_json, created_at, updated_at)
                 VALUES (?, ?, ?, ?, NULL, 'order_handoff', ?, ?, 1, ?, UTC_TIMESTAMP(6), UTC_TIMESTAMP(6))",
                [$candTask, $custId, $ownerId, $actorId, $quoteUuid ?: $handoffUid, 'gz_import_' . substr(hash('sha256', $handoffUid), 0, 16), $tContent]
            );
            $taskId = $candTask;
        }
    }

    $reqKey = 'wfoh-' . substr(hash('sha256', $handoffUid), 0, 24);
    $cfId = \erp_query($db, 'SELECT id FROM customer_followups WHERE request_key=? LIMIT 1', [$reqKey])->fetchColumn();
    if (!$cfId && $custId) {
        $summary = mb_substr("[广州一键导入订单资料包] {$quoteNo} " . ($poNumber ? "({$poNumber}) " : '') . '进入命名建档队列', 0, 250);
        $detail = mb_substr("Handoff: {$handoffUid}\n订单确认人: {$confirmedBy}\n已有编码: " . count($existingModels) . " 款\n待命名建档: " . count($createdNaming) . " 款\nCRM派工ID: " . ($taskId ?: ''), 0, 1950);
        \erp_query(
            $db,
            "INSERT INTO customer_followups
             (customer_id, author_user_id, channel, summary, detail, quote_id, quote_revision, quote_stage, follow_source, request_key, next_action, happened_at, created_at)
             VALUES (?, ?, 'other', ?, ?, ?, 1, 'won', 'quote', ?, '审核命名与正式BOM建档', UTC_TIMESTAMP(6), UTC_TIMESTAMP(6))",
            [$custId, $actorId, $summary, $detail, $quoteUuid, $reqKey]
        );
        $cfId = (int) $db->lastInsertId();
    } else {
        $cfId = $cfId ? (int) $cfId : null;
    }

    return [
        'ok' => true,
        'idempotent_replay' => $replayCount > 0,
        'handoff_uid' => $handoffUid,
        'existing_models' => $existingModels,
        'created_custom_products' => $createdCustom,
        'created_naming_handoffs' => $createdNaming,
        'crm_task_id' => $taskId,
        'customer_followup_id' => $cfId,
        'auto_bom_created' => false,
        'auto_work_order_created' => false,
    ];
}

function bridge_order_import_status(PDO $db, array $actor, string $handoffUid): array
{
    $uid = trim($handoffUid);
    if ($uid === '') {
        throw new \ErpInputError('缺少 handoff_uid。', 422);
    }
    $pat = '%' . $uid . '%';
    $cps = \erp_query($db, "SELECT id, custom_model, name, cost_status, cost_amount, cost_currency, created_at FROM quote_custom_products WHERE create_request_id LIKE 'wfoh-cp-%' AND origin_snapshot_json LIKE ? ORDER BY created_at DESC LIMIT 20", [$pat])->fetchAll(PDO::FETCH_ASSOC);
    $nhs = \erp_query($db, "SELECT id, product_id, status, model_id, model_no, created_at FROM quote_naming_handoffs WHERE request_id LIKE 'wfoh-nh-%' AND payload_json LIKE ? ORDER BY created_at DESC LIMIT 20", [$pat])->fetchAll(PDO::FETCH_ASSOC);
    $tid = substr(hash('sha256', 'wfoh_task:' . $uid), 0, 32);
    $task = \erp_query($db, 'SELECT id, customer_id, source_type, source_id, action_key, created_at FROM crm_tasks WHERE id=? LIMIT 1', [$tid])->fetch(PDO::FETCH_ASSOC);
    return [
        'ok' => true,
        'handoff_uid' => $uid,
        'custom_products' => $cps,
        'naming_handoffs' => $nhs,
        'crm_task' => $task ?: null,
    ];
}
