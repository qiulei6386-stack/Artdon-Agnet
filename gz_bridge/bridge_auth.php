<?php
declare(strict_types=1);

/**
 * Guangzhou ERP AI-Bridge v1 authentication, anti-replay, rate limit, and audit helpers.
 */

const BRIDGE_SECRET_PATH = '/www/server/artdon_secrets/ai_bridge_v1.php';
const BRIDGE_STATE_DIR = '/tmp/artdon_ai_bridge_state';
const BRIDGE_LOG_FILE = '/www/wwwlogs/ai-bridge-v1.log';

function bridge_load_config(): array
{
    if (!is_file(BRIDGE_SECRET_PATH) || !is_readable(BRIDGE_SECRET_PATH)) {
        throw new \RuntimeException('Bridge config file missing or unreadable', 503);
    }
    $cfg = require BRIDGE_SECRET_PATH;
    if (!is_array($cfg) || empty($cfg['keys']) || !is_array($cfg['keys'])) {
        throw new \RuntimeException('Bridge config invalid', 503);
    }
    return [
        'keys' => $cfg['keys'],
        'allowed_ips' => is_array($cfg['allowed_ips'] ?? null) ? $cfg['allowed_ips'] : ['43.167.41.41', '127.0.0.1'],
        'max_skew_sec' => max(30, (int) ($cfg['max_skew_sec'] ?? 120)),
        'rate_limit_per_min' => max(20, (int) ($cfg['rate_limit_per_min'] ?? 180)),
    ];
}

function bridge_json(int $status, array $payload): void
{
    if (!headers_sent()) {
        http_response_code($status);
        header('Content-Type: application/json; charset=utf-8');
        header('Cache-Control: private, no-store');
        header('X-Content-Type-Options: nosniff');
    }
    echo json_encode($payload, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES);
    exit;
}

function bridge_audit_log(array $entry): void
{
    try {
        $entry['ts'] = gmdate('c');
        $line = json_encode($entry, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES) . "\n";
        @file_put_contents(BRIDGE_LOG_FILE, $line, FILE_APPEND | LOCK_EX);
    } catch (\Throwable $e) {
        // Never break responses due to audit write failure
    }
}

function bridge_hdr(array $server, string $name): string
{
    $key = 'HTTP_' . strtoupper(str_replace('-', '_', $name));
    return trim((string) ($server[$key] ?? ''));
}

function bridge_ensure_state_dirs(): void
{
    foreach ([BRIDGE_STATE_DIR, BRIDGE_STATE_DIR . '/nonce', BRIDGE_STATE_DIR . '/rate'] as $dir) {
        if (!is_dir($dir)) {
            @mkdir($dir, 0750, true);
        }
    }
}

function bridge_check_nonce(string $nonce, int $ttlSec = 300): void
{
    if (!preg_match('/\A[a-zA-Z0-9_-]{12,64}\z/', $nonce)) {
        throw new \ErpInputError('Bridge nonce invalid', 401);
    }
    bridge_ensure_state_dirs();
    $dir = BRIDGE_STATE_DIR . '/nonce';
    $file = $dir . '/' . $nonce;
    $fh = @fopen($file, 'x');
    if ($fh === false) {
        throw new \ErpInputError('Replay request detected (duplicate nonce)', 409);
    }
    @fwrite($fh, (string) time());
    @fclose($fh);

    if (mt_rand(1, 20) === 1) {
        $cutoff = time() - $ttlSec;
        foreach (@glob($dir . '/*') ?: [] as $old) {
            if (@filemtime($old) < $cutoff) {
                @unlink($old);
            }
        }
    }
}

function bridge_check_rate_limit(string $keyId, int $limitPerMin): void
{
    bridge_ensure_state_dirs();
    $bucket = gmdate('YmdHi');
    $safeKey = preg_replace('/[^a-zA-Z0-9_-]/', '_', $keyId);
    $path = BRIDGE_STATE_DIR . '/rate/' . $safeKey . '_' . $bucket . '.cnt';
    $fp = @fopen($path, 'c+');
    if ($fp === false) {
        return;
    }
    @flock($fp, LOCK_EX);
    $cur = (int) trim((string) stream_get_contents($fp));
    if ($cur >= $limitPerMin) {
        @flock($fp, LOCK_UN);
        @fclose($fp);
        throw new \ErpInputError('Bridge rate limit exceeded', 429);
    }
    ftruncate($fp, 0);
    rewind($fp);
    fwrite($fp, (string) ($cur + 1));
    @flock($fp, LOCK_UN);
    @fclose($fp);
}

function bridge_authenticate(PDO $db, array $cfg, array $server, string $rawBody): array
{
    $remoteIp = trim((string) ($server['REMOTE_ADDR'] ?? ''));
    if (!in_array($remoteIp, $cfg['allowed_ips'], true)) {
        throw new \ErpInputError('Forbidden IP address', 403);
    }

    $ver = bridge_hdr($server, 'X-Bridge-Version');
    if ($ver !== '1') {
        throw new \ErpInputError('Unsupported bridge version', 401);
    }

    $keyId = bridge_hdr($server, 'X-Bridge-Key-Id');
    $secret = $cfg['keys'][$keyId] ?? '';
    if ($keyId === '' || !is_string($secret) || $secret === '') {
        throw new \ErpInputError('Unknown bridge key id', 401);
    }

    $tsRaw = bridge_hdr($server, 'X-Bridge-Timestamp');
    if (!preg_match('/\A[0-9]{9,12}\z/', $tsRaw)) {
        throw new \ErpInputError('Invalid bridge timestamp', 401);
    }
    $ts = (int) $tsRaw;
    if (abs(time() - $ts) > $cfg['max_skew_sec']) {
        throw new \ErpInputError('Bridge timestamp expired', 401);
    }

    $nonce = bridge_hdr($server, 'X-Bridge-Nonce');
    $actorRaw = bridge_hdr($server, 'X-Bridge-Actor');
    $sig = strtolower(bridge_hdr($server, 'X-Bridge-Signature'));
    if (!preg_match('/\A[a-f0-9]{64}\z/', $sig)) {
        throw new \ErpInputError('Invalid bridge signature format', 401);
    }
    if ($actorRaw === '' || !preg_match('/\A[a-zA-Z0-9._-]{1,64}\z/', $actorRaw)) {
        throw new \ErpInputError('Missing or invalid X-Bridge-Actor', 401);
    }

    $method = strtoupper((string) ($server['REQUEST_METHOD'] ?? 'GET'));
    $requestUri = (string) ($server['REQUEST_URI'] ?? '/');
    $bodyHash = hash('sha256', $rawBody);
    $canonical = "{$method}\n{$requestUri}\n{$tsRaw}\n{$nonce}\n{$actorRaw}\n{$bodyHash}";
    $expected = hash_hmac('sha256', $canonical, $secret);
    if (!hash_equals($expected, $sig)) {
        throw new \ErpInputError('HMAC signature mismatch', 401);
    }

    bridge_check_nonce($nonce);
    bridge_check_rate_limit($keyId, $cfg['rate_limit_per_min']);

    if (ctype_digit($actorRaw)) {
        $stmt = \erp_query(
            $db,
            "SELECT id, username, display_name, auth_version FROM users WHERE id=? AND status='active' LIMIT 1",
            [(int) $actorRaw]
        );
    } else {
        $stmt = \erp_query(
            $db,
            "SELECT id, username, display_name, auth_version FROM users WHERE lower(username)=lower(?) AND status='active' LIMIT 1",
            [$actorRaw]
        );
    }
    $u = $stmt->fetch(PDO::FETCH_ASSOC);
    if (!$u) {
        throw new \ErpInputError('Guangzhou ERP actor not found or inactive', 403);
    }

    return [
        'key_id' => $keyId,
        'nonce' => $nonce,
        'remote_ip' => $remoteIp,
        'user' => [
            'id' => (int) $u['id'],
            'auth_version' => (int) $u['auth_version'],
            'username' => (string) $u['username'],
            'display_name' => (string) ($u['display_name'] ?? ''),
        ],
    ];
}
