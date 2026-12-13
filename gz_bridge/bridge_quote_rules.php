<?php
declare(strict_types=1);

/**
 * Guangzhou ERP authoritative quotation rules, FX rates, commission rules, and bank/term profiles.
 */

use Artdon\Centers\Documents\DocumentsPolicy;

function bridge_quote_rules(PDO $db, array $actor, array $query): array
{
    $caps = DocumentsPolicy::caps($actor);
    $fx = $db->query('SELECT usd_rate, eur_rate, version, updated_at FROM quote_exchange_rates ORDER BY id ASC LIMIT 1')
        ->fetch(PDO::FETCH_ASSOC) ?: [];

    $tplRows = \erp_query(
        $db,
        'SELECT id, name, revision, content_json, updated_at FROM quote_price_templates WHERE deleted_at IS NULL ORDER BY updated_at DESC LIMIT 20'
    )->fetchAll(PDO::FETCH_ASSOC);
    $templates = [];
    foreach ($tplRows as $t) {
        $cfg = json_decode((string) ($t['content_json'] ?? '{}'), true);
        if (!is_array($cfg)) {
            $cfg = [];
        }
        $templates[] = [
            'id' => (string) $t['id'],
            'name' => (string) $t['name'],
            'revision' => (int) ($t['revision'] ?? 1),
            'tiers' => $cfg['tiers'] ?? [],
            'levels' => $cfg['levels'] ?? [],
            'rounding' => $cfg['rounding'] ?? '0.05',
            'minMarginPct' => $cfg['minMarginPct'] ?? '30',
            'updated_at' => (string) ($t['updated_at'] ?? ''),
        ];
    }

    $custId = trim((string) ($query['customer_id'] ?? ''));
    $commSql = 'SELECT id, rule_name, target_type, target_name, commission_mode, commission_value, currency, apply_scope, customer_id, crm_customer_id FROM quote_commission_rules WHERE deleted_at IS NULL AND is_active = 1';
    $commParams = [];
    if ($custId !== '') {
        $commSql .= ' AND (customer_id = ? OR crm_customer_id = ?)';
        array_push($commParams, ctype_digit($custId) ? (int) $custId : 0, $custId);
    }
    $commSql .= ' ORDER BY id ASC LIMIT 50';
    $commissions = \erp_query($db, $commSql, $commParams)->fetchAll(PDO::FETCH_ASSOC);

    $profRows = \erp_query($db, 'SELECT profile_type, legacy_id, name, value_json, version FROM quotation_document_profiles ORDER BY profile_type, legacy_id')
        ->fetchAll(PDO::FETCH_ASSOC);
    $docProfiles = [];
    foreach ($profRows as $pr) {
        $val = json_decode((string) ($pr['value_json'] ?? '{}'), true);
        $docProfiles[(string) $pr['profile_type']][] = [
            'legacy_id' => (int) $pr['legacy_id'],
            'name' => (string) $pr['name'],
            'value' => is_array($val) ? $val : [],
            'version' => (int) ($pr['version'] ?? 1),
        ];
    }

    $userPolicy = \erp_query(
        $db,
        'SELECT role_code, scope_code, max_discount_pct, auto_standard, version FROM quote_user_policies WHERE user_id = ? LIMIT 1',
        [(int) ($actor['id'] ?? 0)]
    )->fetch(PDO::FETCH_ASSOC) ?: null;

    return [
        'exchange_rates' => [
            'usd_rate' => (float) ($fx['usd_rate'] ?? 6.5),
            'eur_rate' => (float) ($fx['eur_rate'] ?? 7.8),
            'version' => (int) ($fx['version'] ?? 1),
            'updated_at' => (string) ($fx['updated_at'] ?? ''),
        ],
        'price_templates' => $templates,
        'commission_rules' => $commissions,
        'document_profiles' => $docProfiles,
        'actor_quote_policy' => $userPolicy,
        'actor_capabilities' => [
            'username' => (string) ($actor['username'] ?? ''),
            'is_admin' => !empty($actor['is_administrator']),
            'view_docs' => (bool) ($caps['view'] ?? false),
            'view_price' => (bool) ($caps['priceView'] ?? false),
        ],
        'active_supplier_prices_count' => (int) $db->query("SELECT COUNT(*) FROM production_supplier_prices WHERE status = 'active'")->fetchColumn(),
    ];
}

function bridge_quote_reserve_number(PDO $db, array $actor, array $body): array
{
    $prefix = strtoupper(preg_replace('/[^A-Z0-9]/i', '', (string) ($body['prefix'] ?? 'AT')) ?: 'AT');
    $prefix = substr($prefix, 0, 6);
    $rawCode = strtoupper(trim((string) ($body['customer_code'] ?? '')));
    $cleanCust = substr(preg_replace('/[^A-Z0-9-]/', '', $rawCode) ?: 'TEMP', 0, 18);
    $ymd = (new \DateTimeImmutable('now', new \DateTimeZone('Asia/Shanghai')))->format('ymd');
    $base = "{$prefix}-{$ymd}{$cleanCust}";

    if (!is_dir(BRIDGE_STATE_DIR)) {
        @mkdir(BRIDGE_STATE_DIR, 0750, true);
    }
    $lockFp = fopen(BRIDGE_STATE_DIR . '/quote_seq.lock', 'c+');
    if ($lockFp === false) {
        throw new \RuntimeException('Failed to open quote sequence lock');
    }
    flock($lockFp, LOCK_EX);
    try {
        $ledgerPath = BRIDGE_STATE_DIR . '/reserved_quotes.json';
        $ledger = is_file($ledgerPath) ? (json_decode((string) file_get_contents($ledgerPath), true) ?: []) : [];
        $cutoff = time() - 7 * 86400;
        $ledger = array_filter($ledger, static fn($ts) => is_int($ts) && $ts >= $cutoff);

        $rows = \erp_query($db, 'SELECT number FROM quote_list_quotes WHERE number LIKE ?', [$base . '%'])->fetchAll(PDO::FETCH_COLUMN);
        $used = array_flip(array_map('strval', $rows));

        $chosen = $base;
        $seq = 1;
        while (isset($used[$chosen]) || isset($ledger[$chosen])) {
            $chosen = sprintf('%s-AI%02d', $base, $seq);
            $seq++;
            if ($seq > 999) {
                throw new \RuntimeException('Quote number sequence exhausted');
            }
        }
        $ledger[$chosen] = time();
        file_put_contents($ledgerPath, json_encode($ledger, JSON_UNESCAPED_SLASHES), LOCK_EX);
    } finally {
        flock($lockFp, LOCK_UN);
        fclose($lockFp);
    }

    return [
        'quote_number' => $chosen,
        'reserved_at' => gmdate('c'),
        'source' => 'gz_erp_bridge',
        'actor' => (string) ($actor['username'] ?? ''),
    ];
}
