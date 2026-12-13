<?php
declare(strict_types=1);

/**
 * Guangzhou ERP CRM read-only bridge handlers (authoritative customer & follow-up data).
 */

function bridge_crm_clean_host(?string $url): string
{
    $s = strtolower(trim((string) $url));
    if ($s === '') {
        return '';
    }
    if (strpos($s, '://') === false) {
        $s = 'https://' . $s;
    }
    $h = (string) (parse_url($s, PHP_URL_HOST) ?: '');
    return substr(preg_replace('/^www\./', '', trim($h, '.')), 0, 120);
}

function bridge_crm_contacts_map(PDO $db, array $customerIds): array
{
    if (!$customerIds) {
        return [];
    }
    $marks = implode(',', array_fill(0, count($customerIds), '?'));
    $emails = [];
    $phones = [];
    $push = static function (array &$bucket, int $cid, string $val, int $cap = 5): void {
        $v = trim($val);
        if ($v === '') {
            return;
        }
        $bucket[$cid] = $bucket[$cid] ?? [];
        if (count($bucket[$cid]) < $cap && !in_array($v, $bucket[$cid], true)) {
            $bucket[$cid][] = $v;
        }
    };

    $ctRows = \erp_query(
        $db,
        "SELECT id, customer_id, email, phone, whatsapp FROM customer_contacts WHERE customer_id IN ($marks)",
        $customerIds
    )->fetchAll(PDO::FETCH_ASSOC);
    foreach ($ctRows as $ct) {
        $cid = (int) $ct['customer_id'];
        if (!empty($ct['email'])) {
            $push($emails, $cid, strtolower((string) $ct['email']));
        }
        foreach (['phone', 'whatsapp'] as $k) {
            if (!empty($ct[$k])) {
                $push($phones, $cid, (string) $ct[$k]);
            }
        }
    }

    $chRows = \erp_query(
        $db,
        "SELECT ct.customer_id, ch.channel, ch.value
         FROM customer_contact_channels ch
         JOIN customer_contacts ct ON ct.id = ch.contact_id
         WHERE ct.customer_id IN ($marks) AND ch.channel IN ('email', 'phone', 'whatsapp')",
        $customerIds
    )->fetchAll(PDO::FETCH_ASSOC);
    foreach ($chRows as $ch) {
        $cid = (int) $ch['customer_id'];
        if ($ch['channel'] === 'email') {
            $push($emails, $cid, strtolower((string) $ch['value']));
        } else {
            $push($phones, $cid, (string) $ch['value']);
        }
    }

    return ['emails' => $emails, 'phones' => $phones];
}

function bridge_crm_search(PDO $db, array $actor, array $query): array
{
    $q = trim((string) ($query['q'] ?? ''));
    $country = strtoupper(trim((string) ($query['country'] ?? '')));
    $level = strtoupper(trim((string) ($query['level'] ?? '')));
    $limit = max(1, min(50, (int) ($query['limit'] ?? 20)));

    $sql = "SELECT c.id, c.public_id, c.code, c.name, c.name_en, c.country_code, c.grade,
                   c.website, c.status, c.last_followup_at,
                   COALESCE(NULLIF(u.display_name, ''), u.username, '') AS owner_name,
                   JSON_UNQUOTE(JSON_EXTRACT(p.profile_json, '$.level')) AS profile_level,
                   JSON_UNQUOTE(JSON_EXTRACT(p.profile_json, '$.currency')) AS profile_currency,
                   JSON_UNQUOTE(JSON_EXTRACT(p.profile_json, '$.language')) AS profile_language
            FROM customers c
            LEFT JOIN customer_profiles p ON p.customer_id = c.id
            LEFT JOIN users u ON u.id = c.owner_user_id
            WHERE c.deleted_at IS NULL AND c.merged_into_customer_id IS NULL";
    $params = [];

    if ($q !== '') {
        $lk = '%' . str_replace(['\\', '%', '_'], ['\\\\', '\\%', '\\_'], $q) . '%';
        $sql .= " AND (c.name LIKE ? OR c.name_en LIKE ? OR CAST(c.code AS CHAR CHARACTER SET utf8mb4) LIKE ? OR c.website LIKE ?
                  OR EXISTS(SELECT 1 FROM customer_contacts ct WHERE ct.customer_id=c.id AND (ct.email LIKE ? OR ct.name LIKE ?))";
        array_push($params, $lk, $lk, $lk, $lk, $lk, $lk);
        if (preg_match('/\b(LEGACY-\d+|(?:EX|CN)\d{2,6})\b/i', $q, $cm)) {
            $sql .= " OR CAST(c.code AS CHAR CHARACTER SET utf8mb4) = ?";
            $params[] = strtoupper($cm[1]);
        }
        $sql .= ')';
    }
    if ($country !== '') {
        $sql .= ' AND upper(CAST(c.country_code AS CHAR CHARACTER SET utf8mb4)) = ?';
        $params[] = $country;
    }
    if ($level !== '') {
        $sql .= " AND (upper(COALESCE(JSON_UNQUOTE(JSON_EXTRACT(p.profile_json, '$.level')), '')) = ? OR upper(c.grade) = ?)";
        array_push($params, $level, $level);
    }

    $sql .= " ORDER BY c.updated_at DESC, c.id DESC LIMIT {$limit}";
    $rows = \erp_query($db, $sql, $params)->fetchAll(PDO::FETCH_ASSOC);
    $map = bridge_crm_contacts_map($db, array_map(static fn($r) => (int) $r['id'], $rows));

    $items = [];
    foreach ($rows as $r) {
        $cid = (int) $r['id'];
        $lvl = trim((string) ($r['profile_level'] ?? ''));
        if ($lvl === '' || $lvl === 'null') {
            $lvl = (string) ($r['grade'] ?? '');
        }
        $cur = trim((string) ($r['profile_currency'] ?? ''));
        $lang = trim((string) ($r['profile_language'] ?? ''));
        $items[] = [
            'id' => $cid,
            'public_id' => (string) ($r['public_id'] ?? ''),
            'code' => (string) ($r['code'] ?? ''),
            'name' => (string) ($r['name'] ?? ''),
            'name_en' => (string) ($r['name_en'] ?? ''),
            'country_code' => (string) ($r['country_code'] ?? ''),
            'level' => $lvl,
            'grade' => (string) ($r['grade'] ?? ''),
            'domain' => bridge_crm_clean_host($r['website'] ?? ''),
            'website' => (string) ($r['website'] ?? ''),
            'status' => (string) ($r['status'] ?? ''),
            'owner_name' => (string) ($r['owner_name'] ?? ''),
            'currency' => ($cur !== '' && $cur !== 'null') ? $cur : 'USD',
            'language' => ($lang !== '' && $lang !== 'null') ? $lang : 'en',
            'emails' => $map['emails'][$cid] ?? [],
            'phones' => $map['phones'][$cid] ?? [],
            'last_followup_at' => (string) ($r['last_followup_at'] ?? ''),
        ];
    }

    return ['items' => $items, 'count' => count($items), 'actor' => $actor['username'] ?? ''];
}

function bridge_crm_detail(PDO $db, array $actor, string $idOrCode): array
{
    $key = trim($idOrCode);
    if ($key === '') {
        throw new \ErpInputError('缺少客户标识', 422);
    }
    $cond = ctype_digit($key) ? 'c.id = ?' : '(c.code = ? OR c.public_id = ?)';
    $bind = ctype_digit($key) ? [(int) $key] : [$key, $key];
    $row = \erp_query(
        $db,
        "SELECT c.*, p.profile_json, COALESCE(NULLIF(u.display_name, ''), u.username, '') AS owner_name
         FROM customers c
         LEFT JOIN customer_profiles p ON p.customer_id = c.id
         LEFT JOIN users u ON u.id = c.owner_user_id
         WHERE c.deleted_at IS NULL AND c.merged_into_customer_id IS NULL AND {$cond} LIMIT 1",
        $bind
    )->fetch(PDO::FETCH_ASSOC);

    if (!$row) {
        throw new \ErpInputError('客户档案不存在', 404);
    }

    $cid = (int) $row['id'];
    $prof = json_decode((string) ($row['profile_json'] ?? '{}'), true);
    if (!is_array($prof)) {
        $prof = [];
    }

    $contacts = \erp_query(
        $db,
        "SELECT id, name, title, email, phone, whatsapp, wechat, is_primary, remark
         FROM customer_contacts WHERE customer_id = ? ORDER BY is_primary DESC, id ASC LIMIT 20",
        [$cid]
    )->fetchAll(PDO::FETCH_ASSOC);

    $quotes = \erp_query(
        $db,
        "SELECT quote_id, status, number, revision, currency, total, line_count, models_text, created_at
         FROM quote_list_quotes WHERE customer_id = ? ORDER BY created_at DESC LIMIT 10",
        [$cid]
    )->fetchAll(PDO::FETCH_ASSOC);

    $followups = \erp_query(
        $db,
        "SELECT id, channel, summary, LEFT(COALESCE(detail, ''), 300) AS detail, quote_id, quote_stage,
                next_action, next_at, happened_at, created_at
         FROM customer_followups WHERE customer_id = ? ORDER BY COALESCE(happened_at, created_at) DESC LIMIT 10",
        [$cid]
    )->fetchAll(PDO::FETCH_ASSOC);

    $commissions = \erp_query(
        $db,
        "SELECT id, rule_name, target_type, target_name, commission_mode, commission_value, currency, apply_scope
         FROM quote_commission_rules
         WHERE deleted_at IS NULL AND is_active = 1 AND (customer_id = ? OR crm_customer_id = ? OR target_name = ?)
         LIMIT 10",
        [$cid, (string) ($row['code'] ?? ''), (string) ($row['name'] ?? '')]
    )->fetchAll(PDO::FETCH_ASSOC);

    return [
        'customer' => [
            'id' => $cid,
            'public_id' => (string) ($row['public_id'] ?? ''),
            'code' => (string) ($row['code'] ?? ''),
            'name' => (string) ($row['name'] ?? ''),
            'name_en' => (string) ($row['name_en'] ?? ''),
            'country_code' => (string) ($row['country_code'] ?? ''),
            'level' => (string) ($prof['level'] ?? $row['grade'] ?? ''),
            'grade' => (string) ($row['grade'] ?? ''),
            'owner_name' => (string) ($row['owner_name'] ?? ''),
            'website' => (string) ($row['website'] ?? ''),
            'domain' => bridge_crm_clean_host($row['website'] ?? ''),
            'address' => (string) ($row['address'] ?? ''),
            'status' => (string) ($row['status'] ?? ''),
            'currency' => (string) ($prof['currency'] ?? 'USD'),
            'language' => (string) ($prof['language'] ?? 'en'),
            'terms' => (string) ($prof['terms'] ?? ''),
            'stage' => (string) ($prof['stage'] ?? ''),
            'city' => (string) ($prof['city'] ?? ''),
            'notes' => mb_substr((string) ($prof['notes'] ?? $row['remark'] ?? ''), 0, 1200, 'UTF-8'),
        ],
        'contacts' => $contacts,
        'recent_quotes' => $quotes,
        'recent_followups' => $followups,
        'commission_rules' => $commissions,
        'actor' => $actor['username'] ?? '',
    ];
}
