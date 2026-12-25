<?php
declare(strict_types=1);

if (PHP_SAPI !== 'cli') exit(1);
$raw = stream_get_contents(STDIN);
$lead = json_decode($raw ?: '', true);
if (!is_array($lead) || empty($lead['name'])) {
    fwrite(STDERR, "Invalid JSON lead input\n");
    exit(2);
}

require_once '/www/server/artdon_runtime/new_erp/services/customer/current/service/bootstrap.php';
require_once __DIR__ . '/gz_research_upsert.php';

function norm_host(?string $u): string {
    $s = strtolower(trim((string) $u));
    if ($s === '') return '';
    if (strpos($s, '://') === false) $s = 'https://' . $s;
    $h = (string) (parse_url($s, PHP_URL_HOST) ?: '');
    $h = preg_replace('/^www\./', '', trim($h, '.'));
    return $h;
}

function map_country(string $c): string {
    $k = strtolower(trim($c));
    $map = [
        'vietnam' => 'VN', 'vn' => 'VN', '越南' => 'VN',
        'thailand' => 'TH', 'th' => 'TH', '泰国' => 'TH',
        'singapore' => 'SG', 'sg' => 'SG', '新加坡' => 'SG',
        'malaysia' => 'MY', 'my' => 'MY', '马来西亚' => 'MY',
        'germany' => 'DE', 'de' => 'DE', '德国' => 'DE',
        'usa' => 'US', 'united states' => 'US', 'us' => 'US', '美国' => 'US',
        'uk' => 'GB', 'united kingdom' => 'GB', 'gb' => 'GB', '英国' => 'GB',
        'japan' => 'JP', 'jp' => 'JP', '日本' => 'JP',
        'korea' => 'KR', 'south korea' => 'KR', 'kr' => 'KR', '韩国' => 'KR',
        'india' => 'IN', 'in' => 'IN', '印度' => 'IN',
        'uae' => 'AE', 'ae' => 'AE', '阿联酋' => 'AE',
        'saudi arabia' => 'SA', 'sa' => 'SA', '沙特' => 'SA',
        'france' => 'FR', 'fr' => 'FR', '法国' => 'FR',
        'china' => 'CN', 'cn' => 'CN', '中国' => 'CN',
        'hong kong' => 'HK', 'hk' => 'HK', 'taiwan' => 'TW', 'tw' => 'TW',
    ];
    foreach ($map as $key => $code) {
        if ($k === $key || strpos($k, $key) !== false) {
            return in_array($code, CUSTOMER_COUNTRIES, true) ? $code : '';
        }
    }
    return '';
}

function map_country_zh(string $c): string {
    $k = strtolower(trim($c));
    $map = [
        'egypt' => '埃及', 'morocco' => '摩洛哥', 'tunisia' => '突尼斯',
        'saudi arabia' => '沙特阿拉伯', 'uae' => '阿联酋', 'united arab emirates' => '阿联酋',
        'vietnam' => '越南', 'thailand' => '泰国', 'singapore' => '新加坡',
        'malaysia' => '马来西亚', 'indonesia' => '印尼', 'philippines' => '菲律宾',
        'germany' => '德国', 'france' => '法国', 'uk' => '英国', 'united kingdom' => '英国',
        'usa' => '美国', 'united states' => '美国', 'australia' => '澳大利亚',
    ];
    foreach ($map as $key => $zh) {
        if ($k === $key || strpos($k, $key) !== false) return $zh;
    }
    return trim($c);
}

function resolve_gz_level(array $lead, array $rj): string {
    $valid = ['p0' => 'P0', 'p1' => 'P1', 'p2' => 'P2', 'p3' => 'P3', 'p4' => 'P4', 'p5' => 'P5', 'blacklist' => 'Blacklist'];
    $raw = strtolower(trim((string) ($lead['customer_level'] ?? '')));
    if ($raw !== '' && isset($valid[$raw])) return $valid[$raw];
    $pj = is_array($lead['profile_json'] ?? null) ? $lead['profile_json'] : [];
    $sc = (float) ($rj['fit_score'] ?? ($pj['fit_score']['v'] ?? 0));
    if ($sc >= 92) return 'P1';
    if ($sc >= 85) return 'P2';
    if ($sc >= 70) return 'P3';
    if ($sc > 0) return 'P4';
    return 'P3';
}

function merge_review_note(string $current, string $reviewNote): string {
    $note = trim($reviewNote);
    if ($note === '') return mb_substr(trim($current), 0, 960, 'UTF-8');
    $line = '【审核备注】' . $note;
    $cur = trim($current);
    if ($cur !== '' && mb_strpos($cur, $line) !== false) {
        return mb_substr($cur, 0, 960, 'UTF-8');
    }
    $clean = preg_replace('/\A(?:【审核备注】[^\r\n]*(?:\r?\n)+)/u', '', $cur) ?? $cur;
    $merged = $clean !== '' ? ($line . "\n" . $clean) : $line;
    return mb_substr($merged, 0, 960, 'UTF-8');
}

$db = erp_db();
$ownerUser = erp_query($db, "SELECT id, auth_version, display_name FROM users WHERE lower(username)='sukie' AND status='active' LIMIT 1")->fetch(PDO::FETCH_ASSOC);
if (!$ownerUser) {
    fwrite(STDERR, "Owner user sukie not found\n");
    exit(3);
}
$actor = ['id' => (int) $ownerUser['id'], 'auth_version' => (int) $ownerUser['auth_version']];

$name = mb_substr(trim((string) $lead['name']), 0, 160, 'UTF-8');
$dom = norm_host((string) ($lead['domain'] ?? ''));
$email = strtolower(trim((string) ($lead['email'] ?? '')));
$reviewNote = trim((string) ($lead['review_note'] ?? ''));
$prevUuid = trim((string) ($lead['gz_customer_uuid'] ?? ''));
$prevCode = trim((string) ($lead['gz_customer_code'] ?? ''));

// Strict deduplication before create (prefer known gz_customer_uuid / gz_customer_code)
$existing = null;
if ($prevUuid !== '') {
    $existing = erp_query($db, "SELECT id, public_id, code, name, website, owner_user_id FROM customers WHERE deleted_at IS NULL AND merged_into_customer_id IS NULL AND public_id = ? LIMIT 1", [$prevUuid])->fetch(PDO::FETCH_ASSOC);
}
if (!$existing && $prevCode !== '') {
    $existing = erp_query($db, "SELECT id, public_id, code, name, website, owner_user_id FROM customers WHERE deleted_at IS NULL AND merged_into_customer_id IS NULL AND code = ? LIMIT 1", [$prevCode])->fetch(PDO::FETCH_ASSOC);
}
if (!$existing && $dom !== '') {
    $cands = erp_query($db, "SELECT id, public_id, code, name, website, owner_user_id FROM customers WHERE deleted_at IS NULL AND merged_into_customer_id IS NULL AND website LIKE ? LIMIT 10", ['%' . $dom . '%'])->fetchAll(PDO::FETCH_ASSOC);
    foreach ($cands as $c) {
        if (norm_host($c['website'] ?? '') === $dom) { $existing = $c; break; }
    }
}
if (!$existing) {
    $existing = erp_query($db, "SELECT id, public_id, code, name, website, owner_user_id FROM customers WHERE deleted_at IS NULL AND merged_into_customer_id IS NULL AND (lower(name)=lower(?) OR lower(COALESCE(name_en,''))=lower(?)) LIMIT 1", [$name, $name])->fetch(PDO::FETCH_ASSOC);
}
if (!$existing && $email !== '') {
    $existing = erp_query($db, "SELECT c.id, c.public_id, c.code, c.name, c.website, c.owner_user_id FROM customers c JOIN customer_contacts ct ON ct.customer_id=c.id JOIN customer_contact_channels ch ON ch.contact_id=ct.id WHERE c.deleted_at IS NULL AND c.merged_into_customer_id IS NULL AND ch.channel='email' AND lower(ch.value)=? LIMIT 1", [$email])->fetch(PDO::FETCH_ASSOC);
}

if ($existing) {
    $fromGzSelf = trim((string) ($lead['source'] ?? '')) === '广州CRM自建';
    if ($reviewNote !== '' && !$fromGzSelf) {
        $row = erp_query($db, "SELECT c.*, cp.profile_json FROM customers c LEFT JOIN customer_profiles cp ON cp.customer_id=c.id WHERE c.id=? LIMIT 1", [(int) $existing['id']])->fetch(PDO::FETCH_ASSOC);
        if ($row) {
            $newRemark = merge_review_note((string) ($row['remark'] ?? ''), $reviewNote);
            erp_query($db, "UPDATE customers SET remark=?, version=version+1, updated_at=UTC_TIMESTAMP(6) WHERE id=?", [$newRemark, (int) $row['id']]);
            $prof = \Artdon\Centers\Customer\CustomerStore::profile($row);
            $prof['notes'] = merge_review_note((string) ($prof['notes'] ?? $row['remark'] ?? ''), $reviewNote);
            \Artdon\Centers\Customer\CustomerStore::writeProfile($db, (int) $row['id'], $prof);
        }
    }
    $resStats = upsert_customer_research_dossier($db, (int) $existing['id'], $lead);
    echo json_encode([
        'status' => $prevUuid !== '' ? 'synced' : 'linked_existing',
        'gz_customer_code' => (string) $existing['code'],
        'gz_customer_uuid' => (string) $existing['public_id'],
        'gz_owner_name' => 'SUKIE',
        'matched_name' => (string) $existing['name'],
        'research' => $resStats,
    ], JSON_UNESCAPED_UNICODE) . "\n";
    exit(0);
}

$rj = is_array($lead['research_json'] ?? null) ? $lead['research_json'] : [];
$cp = is_array($rj['company_profile'] ?? null) ? $rj['company_profile'] : [];
$cv = is_array($rj['contacts_verified'] ?? null) ? $rj['contacts_verified'] : [];

$level = resolve_gz_level($lead, $rj);
$cc = map_country((string) ($lead['country'] ?? ''));
$countryDisplay = map_country_zh((string) ($lead['country'] ?? ''));
$website = $dom !== '' ? mb_substr('https://' . $dom, 0, 190, 'UTF-8') : '';
$addr = trim((string) ($cp['headquarters_address'] ?? ''));
if ($addr === '') {
    $addr = trim(implode(', ', array_filter([trim((string) ($lead['city'] ?? '')), trim((string) ($lead['country'] ?? ''))])));
}
$addr = mb_substr($addr, 0, 255, 'UTF-8');

$summary = trim((string) ($rj['executive_summary'] ?? $lead['ai_note'] ?? ''));
$pCnt = is_array($rj['website_products'] ?? null) ? count($rj['website_products']) : 0;
$cCnt = is_array($rj['project_cases'] ?? null) ? count($rj['project_cases']) : 0;
$baseRemark = "[AI工作流背调入库 · {$level}] 区域:{$lead['country']} {$lead['city']} | 官网产品:{$pCnt} 案例:{$cCnt}\n{$summary}";
$remark = merge_review_note($baseRemark, $reviewNote);

$emails = array_values(array_unique(array_filter(array_merge($email ? [$email] : [], is_array($cv['emails'] ?? null) ? $cv['emails'] : []))));
$phones = array_values(array_unique(array_filter(array_merge(!empty($lead['phone']) ? [trim((string) $lead['phone'])] : [], is_array($cv['phones'] ?? null) ? $cv['phones'] : []))));
$was = array_values(array_unique(array_filter(is_array($cv['whatsapp'] ?? null) ? $cv['whatsapp'] : [])));

$channels = [];
foreach (array_slice($emails, 0, 2) as $em) $channels[] = ['channel' => 'email', 'value' => mb_substr((string) $em, 0, 180, 'UTF-8'), 'label' => '官网核验'];
foreach (array_slice($phones, 0, 2) as $ph) $channels[] = ['channel' => 'phone', 'value' => mb_substr((string) $ph, 0, 180, 'UTF-8'), 'label' => '官网电话'];
foreach (array_slice($was, 0, 1) as $wa) $channels[] = ['channel' => 'whatsapp', 'value' => mb_substr((string) $wa, 0, 180, 'UTF-8'), 'label' => 'WhatsApp'];

$ctName = mb_substr(trim((string) ($lead['contact'] ?? '')) ?: ($name . ' Team'), 0, 95, 'UTF-8');
$payloadArr = [
    'addresses' => $addr !== '' ? [['kind' => 'company', 'label' => '总部/展厅', 'country' => $cc, 'detail' => $addr, 'primary' => true]] : [],
    'contacts' => !empty($channels) ? [['name' => $ctName, 'title' => 'AI背调联系人', 'primary' => true, 'channels' => $channels]] : [],
];

$input = [
    'name' => $name,
    'name_en' => $name,
    'country_code' => $cc,
    'grade' => '',
    'source' => '推广',
    'website' => $website,
    'address' => $addr,
    'remark' => $remark,
    'promo' => ['online', 'email'],
    'payload' => json_encode($payloadArr, JSON_UNESCAPED_UNICODE),
];

$uuid = \Artdon\Centers\Customer\CustomerCreateAction::run($db, $actor, $input, erp_context());
$created = erp_query($db, "SELECT id, code, public_id FROM customers WHERE public_id = ? LIMIT 1", [$uuid])->fetch(PDO::FETCH_ASSOC);
if ($created && !empty($created['id'])) {
    $profile = [
        'name' => $name,
        'nameEn' => $name,
        'shortName' => '',
        'country' => $countryDisplay,
        'city' => trim((string) ($lead['city'] ?? '')),
        'region' => '',
        'level' => $level,
        'stage' => '潜在',
        'status' => 'lead',
        'lifecycleKey' => 'lead',
        'pool' => 'private',
        'ownerId' => (int) $ownerUser['id'],
        'assistantOwnerIds' => [],
        'source' => '推广',
        'sourceTags' => ['ai_workflow'],
        'mode' => 'OEM',
        'currency' => 'USD',
        'language' => 'English',
        'website' => $website,
        'address' => $addr,
        'email' => (string) ($emails[0] ?? ''),
        'phone' => (string) ($phones[0] ?? ''),
        'whatsapp' => (string) ($was[0] ?? ''),
        'notes' => $remark,
        'customerCode' => (string) ($created['code'] ?? ''),
        'customerDomain' => $dom,
        'customerTags' => [],
        'groups' => [],
        'riskLevel' => 'healthy',
        'entryMode' => 'direct',
        'promotionChannels' => ['online', 'email'],
        'promotionStatus' => 'not_promoted',
    ];
    \Artdon\Centers\Customer\CustomerStore::writeProfile($db, (int) $created['id'], $profile);
    $resStats = upsert_customer_research_dossier($db, (int) $created['id'], $lead);
} else {
    $resStats = ['skipped' => 'no_customer'];
}

echo json_encode([
    'status' => 'synced',
    'gz_customer_code' => (string) ($created['code'] ?? ''),
    'gz_customer_uuid' => (string) ($created['public_id'] ?? $uuid),
    'gz_owner_name' => 'SUKIE (' . (string) $ownerUser['display_name'] . ')',
    'gz_level' => $level,
    'research' => $resStats,
], JSON_UNESCAPED_UNICODE) . "\n";
