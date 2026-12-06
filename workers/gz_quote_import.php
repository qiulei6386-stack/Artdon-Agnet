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
require_once __DIR__ . '/gz_quote_builder.php';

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

function resolve_customer(PDO $db, array $in): ?array
{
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
            try {
                $c = \erp_query($db, $sql, $params)->fetch(PDO::FETCH_ASSOC);
                if ($c) return $c;
            } catch (\PDOException $e) {
            }
        }
    }
    return null;
}

function candidate_users(PDO $db, int $ownerId): array
{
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

function load_profile(PDO $db, string $type, int $legacyId, int $fallbackId): array
{
    $r = \erp_query($db, "SELECT legacy_id, name, value_json FROM quotation_document_profiles WHERE profile_type=? AND legacy_id IN (?,?) ORDER BY (legacy_id=?) DESC LIMIT 1", [$type, $legacyId, $fallbackId, $legacyId])->fetch(PDO::FETCH_ASSOC);
    if (!$r) return ['id' => $fallbackId, 'name' => '', 'value' => []];
    return ['id' => (int) $r['legacy_id'], 'name' => (string) $r['name'], 'value' => json_decode((string) $r['value_json'], true) ?: []];
}

if ($mode === 'remove') {
    $gzId = (string) ($input['gz_quote_id'] ?? '');
    $cands = candidate_users($db, 11);
    foreach ($cands as $u) {
        try {
            $res = AccessContext::run($db, ['id' => (int) $u['id'], 'auth_version' => (int) $u['auth_version']], static function (array $actor) use ($db, $gzId): array {
                $actor = UserPolicy::attach($db, $actor);
                $row = QuoteStore::row($db, $actor, $gzId, true);
                return QuoteStore::command($db, $actor, [
                    'action' => 'remove', 'id' => $gzId, 'expectedVersion' => (int) $row['version'],
                    'requestId' => 'aiq_rm_' . substr(str_replace('-', '', $gzId), 0, 24), 'reason' => 'smoke test cleanup',
                ], erp_context());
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
$hdr = load_profile($db, 'header', (int) ($input['header_id'] ?? 1), 1);
$bnk = load_profile($db, 'bank', (int) ($input['bank_id'] ?? 3), 3);
$trm = load_profile($db, 'terms', (int) ($input['terms_id'] ?? 3), 3);
$built = gz_build_quote_payload($db, $cust, $input, $hdr, $bnk, $trm);
$record = $built['record'];
$workspace = $built['workspace'];

$targetAction = (string) ($input['target_action'] ?? 'draft');
$existingGzId = trim((string) ($input['gz_quote_id'] ?? ''));
$refreshDraft = !empty($input['refresh_draft']);
$cands = candidate_users($db, (int) ($cust['owner_user_id'] ?? 0));
$lastErr = '没有可用广州操作账号';

foreach ($cands as $u) {
    try {
        $out = AccessContext::run($db, ['id' => (int) $u['id'], 'auth_version' => (int) $u['auth_version']], static function (array $actor) use ($db, $u, $cust, $qid, $record, $workspace, $existingGzId, $refreshDraft, $targetAction): array {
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
                if ($refreshDraft && ($row['status'] ?? '') === 'draft') {
                    $ver = (int) $row['version'];
                    $updReq = substr('aiq_upd_' . preg_replace('/[^A-Za-z0-9_-]/', '_', $qid) . '_v' . $ver . '_' . substr(md5($qid . time()), 0, 6), 0, 78);
                    $res = QuoteStore::command($db, $actor, [
                        'action' => 'save', 'id' => $existingGzId, 'expectedVersion' => $ver, 'requestId' => $updReq,
                        'record' => $record, 'workspace' => $workspace, 'reason' => 'AI工作流按广州原生口径刷新草稿',
                    ], erp_context());
                    $rec = $res['record'];
                } else {
                    $rec = QuoteStore::dto($db, $actor, $row);
                }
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
