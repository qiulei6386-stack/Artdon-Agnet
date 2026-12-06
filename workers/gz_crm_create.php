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

// Strict deduplication before create
$existing = null;
if ($dom !== '') {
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
    echo json_encode([
        'status' => 'linked_existing',
        'gz_customer_code' => (string) $existing['code'],
        'gz_customer_uuid' => (string) $existing['public_id'],
        'gz_owner_name' => 'SUKIE',
        'matched_name' => (string) $existing['name'],
    ], JSON_UNESCAPED_UNICODE) . "\n";
    exit(0);
}

$rj = is_array($lead['research_json'] ?? null) ? $lead['research_json'] : [];
$cp = is_array($rj['company_profile'] ?? null) ? $rj['company_profile'] : [];
$cv = is_array($rj['contacts_verified'] ?? null) ? $rj['contacts_verified'] : [];

$grade = strtoupper(trim((string) ($rj['fit_grade'] ?? 'B')));
if (!in_array($grade, ['A', 'B', 'C', 'D'], true)) $grade = 'B';
$cc = map_country((string) ($lead['country'] ?? ''));
$website = $dom !== '' ? mb_substr('https://' . $dom, 0, 190, 'UTF-8') : '';
$addr = trim((string) ($cp['headquarters_address'] ?? ''));
if ($addr === '') {
    $addr = trim(implode(', ', array_filter([trim((string) ($lead['city'] ?? '')), trim((string) ($lead['country'] ?? ''))])));
}
$addr = mb_substr($addr, 0, 255, 'UTF-8');

$summary = trim((string) ($rj['executive_summary'] ?? $lead['ai_note'] ?? ''));
$pCnt = is_array($rj['website_products'] ?? null) ? count($rj['website_products']) : 0;
$cCnt = is_array($rj['project_cases'] ?? null) ? count($rj['project_cases']) : 0;
$remark = mb_substr("[AI工作流背调入库] 区域:{$lead['country']} {$lead['city']} | 官网产品:{$pCnt} 案例:{$cCnt}\n{$summary}", 0, 960, 'UTF-8');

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
    'grade' => $grade,
    'source' => '推广',
    'website' => $website,
    'address' => $addr,
    'remark' => $remark,
    'promo' => ['online', 'email'],
    'payload' => json_encode($payloadArr, JSON_UNESCAPED_UNICODE),
];

$uuid = \Artdon\Centers\Customer\CustomerCreateAction::run($db, $actor, $input, erp_context());
$created = erp_query($db, "SELECT code, public_id FROM customers WHERE public_id = ? LIMIT 1", [$uuid])->fetch(PDO::FETCH_ASSOC);

echo json_encode([
    'status' => 'synced',
    'gz_customer_code' => (string) ($created['code'] ?? ''),
    'gz_customer_uuid' => (string) ($created['public_id'] ?? $uuid),
    'gz_owner_name' => 'SUKIE (' . (string) $ownerUser['display_name'] . ')',
], JSON_UNESCAPED_UNICODE) . "\n";
