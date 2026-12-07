<?php
declare(strict_types=1);

if (PHP_SAPI !== 'cli') exit(1);
require_once '/www/server/artdon_runtime/new_erp/services/customer/current/service/bootstrap.php';

function norm_host(?string $u): string {
    $s = strtolower(trim((string) $u));
    if ($s === '') return '';
    if (strpos($s, '://') === false) $s = 'https://' . $s;
    $h = (string) (parse_url($s, PHP_URL_HOST) ?: '');
    $h = preg_replace('/^www\./', '', trim($h, '.'));
    return substr($h, 0, 120);
}

function add_unique(array &$bucket, int $cid, string $val, int $limit = 6): void {
    $v = trim($val);
    if ($v === '') return;
    if (!isset($bucket[$cid])) $bucket[$cid] = [];
    if (count($bucket[$cid]) >= $limit || in_array($v, $bucket[$cid], true)) return;
    $bucket[$cid][] = $v;
}

$db = erp_db();
$rows = erp_query(
    $db,
    "SELECT c.id, c.public_id, c.code, c.name, c.name_en, c.country_code, c.grade, c.website, c.status,
            COALESCE(NULLIF(u.display_name, ''), u.username, '') AS owner_name
     FROM customers c
     LEFT JOIN users u ON u.id = c.owner_user_id
     WHERE c.deleted_at IS NULL AND c.merged_into_customer_id IS NULL
     ORDER BY c.id ASC"
)->fetchAll(PDO::FETCH_ASSOC);

$emails = [];
$phones = [];
$ctRows = erp_query($db, "SELECT customer_id, email, phone, whatsapp FROM customer_contacts")->fetchAll(PDO::FETCH_ASSOC);
foreach ($ctRows as $ct) {
    $cid = (int) ($ct['customer_id'] ?? 0);
    if ($cid <= 0) continue;
    if (!empty($ct['email'])) add_unique($emails, $cid, strtolower(trim((string) $ct['email'])));
    foreach (['phone', 'whatsapp'] as $k) {
        if (!empty($ct[$k])) add_unique($phones, $cid, trim((string) $ct[$k]));
    }
}

$chRows = erp_query(
    $db,
    "SELECT ct.customer_id, ch.channel, ch.value
     FROM customer_contact_channels ch
     JOIN customer_contacts ct ON ct.id = ch.contact_id
     WHERE ch.channel IN ('email', 'phone', 'whatsapp')"
)->fetchAll(PDO::FETCH_ASSOC);
foreach ($chRows as $ch) {
    $cid = (int) ($ch['customer_id'] ?? 0);
    if ($cid <= 0) continue;
    if (($ch['channel'] ?? '') === 'email') {
        add_unique($emails, $cid, strtolower(trim((string) ($ch['value'] ?? ''))));
    } else {
        add_unique($phones, $cid, trim((string) ($ch['value'] ?? '')));
    }
}

$out = [];
foreach ($rows as $r) {
    $cid = (int) $r['id'];
    $out[] = [
        'gz_id' => $cid,
        'public_id' => (string) ($r['public_id'] ?? ''),
        'code' => (string) ($r['code'] ?? ''),
        'name' => (string) ($r['name'] ?? ''),
        'name_en' => (string) ($r['name_en'] ?? ''),
        'country_code' => (string) ($r['country_code'] ?? ''),
        'grade' => (string) ($r['grade'] ?? ''),
        'domain' => norm_host($r['website'] ?? ''),
        'status' => (string) ($r['status'] ?? ''),
        'owner_name' => (string) ($r['owner_name'] ?? ''),
        'emails' => $emails[$cid] ?? [],
        'phones' => $phones[$cid] ?? [],
        'source' => 'gz_erp_customer',
    ];
}

echo json_encode(['customers' => $out], JSON_UNESCAPED_UNICODE) . "\n";
