<?php
declare(strict_types=1);

/**
 * Guangzhou ERP AI-Bridge v1 HTTP front controller (/api/ai-bridge/v1/*).
 * Deployed outside release trees at /opt/artdon-ai-bridge/index.php.
 */

use Artdon\Centers\Base\AccessContext;
use Artdon\Centers\Documents\DocumentsCos;
use Artdon\Centers\Documents\DocumentsPolicy;

$t0 = microtime(true);
$method = strtoupper((string) ($_SERVER['REQUEST_METHOD'] ?? 'GET'));
$uriPath = (string) (parse_url((string) ($_SERVER['REQUEST_URI'] ?? '/'), PHP_URL_PATH) ?: '/');
$route = preg_replace('#\A/api/ai-bridge/v1#', '', $uriPath) ?: '/';
$rawBody = (string) (file_get_contents('php://input') ?: '');
$actorName = '';
$nonce = '';
$status = 200;

if (strncmp($route, '/mail/', 6) === 0) {
    require_once '/www/server/artdon_runtime/new_erp/services/mail/current/service/bootstrap.php';
    require_once __DIR__ . '/bridge_auth.php';
    require_once __DIR__ . '/bridge_mail.php';
    require_once __DIR__ . '/bridge_followup.php';
} else {
    $erpRoot = '/www/wwwroot/new-artdon-erp/current';
    require_once $erpRoot . '/app/bootstrap.php';
    require_once $erpRoot . '/centers/documents/bootstrap.php';
    require_once $erpRoot . '/centers/quotation/bootstrap.php';
    require_once __DIR__ . '/bridge_auth.php';
    require_once __DIR__ . '/bridge_crm.php';
    require_once __DIR__ . '/bridge_suppliers.php';
    require_once __DIR__ . '/bridge_suppliers_extract.php';
    require_once __DIR__ . '/bridge_quote_rules.php';
    require_once __DIR__ . '/bridge_quote_sync.php';
    require_once __DIR__ . '/bridge_followup.php';
    require_once __DIR__ . '/bridge_order_import.php';
}

try {
    $cfg = bridge_load_config();
    $db = erp_db();
    $auth = bridge_authenticate($db, $cfg, $_SERVER, $rawBody);
    $actorName = $auth['user']['username'];
    $nonce = $auth['nonce'];

    if (!in_array($method, ['GET', 'HEAD', 'POST'], true)) {
        throw new \ErpInputError('Method not allowed', 405);
    }
    $body = [];
    if ($method === 'POST' && trim($rawBody) !== '') {
        $decoded = json_decode($rawBody, true, 32, JSON_THROW_ON_ERROR);
        if (!is_array($decoded)) {
            throw new \ErpInputError('JSON body must be an object', 422);
        }
        $body = $decoded;
    }

    if (preg_match('#\A/suppliers/assets/([a-zA-Z0-9_-]+)/([a-z0-9_]+)/([a-zA-Z0-9._-]+)\z#', $route, $m) && in_array($method, ['GET', 'HEAD'], true)) {
        bridge_audit_log(['ok' => true, 'status' => 200, 'method' => $method, 'route' => $route, 'actor' => $actorName, 'nonce' => $nonce, 'ms' => (int) round((microtime(true) - $t0) * 1000)]);
        AccessContext::run($db, $auth['user'], static function (array $actor) use ($db, $m, $method): void {
            bridge_supplier_stream_asset($db, $actor, $m[1], $m[2], $m[3], $method);
        });
        exit;
    }
    if (preg_match('#\A/suppliers/product-images/([a-zA-Z0-9_-]+)\z#', $route, $m) && in_array($method, ['GET', 'HEAD'], true)) {
        $kind = (string) ($_GET['kind'] ?? 'thumb');
        bridge_audit_log(['ok' => true, 'status' => 200, 'method' => $method, 'route' => $route, 'actor' => $actorName, 'nonce' => $nonce, 'ms' => (int) round((microtime(true) - $t0) * 1000)]);
        AccessContext::run($db, $auth['user'], static function (array $actor) use ($db, $m, $kind, $method): void {
            bridge_supplier_stream_product_image($db, $actor, $m[1], $kind, $method);
        });
        exit;
    }

    if ($method === 'POST' && $route === '/mail/send') {
        $data = bridge_mail_send($db, $auth['user'], $body);
        bridge_audit_log(['ok' => true, 'status' => 200, 'method' => $method, 'route' => $route, 'actor' => $actorName, 'nonce' => $nonce, 'ms' => (int) round((microtime(true) - $t0) * 1000)]);
        bridge_json(200, ['ok' => true, 'data' => $data]);
    }

    $exclusive = ($method === 'POST' && $route === '/quote/sync');
    $data = AccessContext::run($db, $auth['user'], static function (array $actor) use ($db, $method, $route, $body, $auth): array {
        $actor['username'] = (string) ($actor['username'] ?? $auth['user']['username'] ?? '');
        if ($method === 'GET' && $route === '/health') {
            $caps = DocumentsPolicy::caps($actor);
            $cos = new DocumentsCos();
            $safeCount = static function (PDO $db, string $sql): int {
                try {
                    return (int) $db->query($sql)->fetchColumn();
                } catch (\Throwable $e) {
                    return 0;
                }
            };
            return [
                'ok' => true,
                'bridge_version' => 'v1',
                'db' => 'ok',
                'cos_configured' => $cos->isConfigured(),
                'actor' => $actor['username'] ?? '',
                'capabilities' => ['docs_view' => (bool) ($caps['view'] ?? false), 'price_view' => (bool) ($caps['priceView'] ?? false)],
                'counts' => [
                    'customers' => $safeCount($db, 'SELECT COUNT(*) FROM customers WHERE deleted_at IS NULL AND merged_into_customer_id IS NULL'),
                    'supplier_docs' => $safeCount($db, "SELECT COUNT(*) FROM supplier_documents WHERE status='active' AND deleted_at IS NULL"),
                    'supplier_products' => $safeCount($db, 'SELECT COUNT(*) FROM supplier_product_index WHERE is_active = 1'),
                    'supplier_variants' => $safeCount($db, 'SELECT COUNT(*) FROM supplier_product_variants'),
                    'supplier_prices' => $safeCount($db, 'SELECT COUNT(*) FROM supplier_product_prices WHERE is_current = 1'),
                    'param_values' => $safeCount($db, "SELECT COUNT(*) FROM supplier_doc_param_values WHERE status <> 'rejected'"),
                    'search_chunks' => $safeCount($db, 'SELECT COUNT(*) FROM supplier_doc_search_chunks'),
                    'preview_assets' => $safeCount($db, 'SELECT COUNT(*) FROM supplier_doc_preview_assets'),
                ],
                'server_time_utc' => gmdate('c'),
            ];
        }
        if ($method === 'GET' && $route === '/crm/customers') {
            return bridge_crm_search($db, $actor, $_GET);
        }
        if ($method === 'GET' && preg_match('#\A/crm/customers/([^/]+)\z#', $route, $m)) {
            return bridge_crm_detail($db, $actor, rawurldecode($m[1]));
        }
        if ($method === 'GET' && $route === '/suppliers/params') {
            return bridge_suppliers_params($db, $actor);
        }
        if ($method === 'POST' && $route === '/suppliers/search') {
            return bridge_suppliers_search($db, $actor, $body);
        }
        if ($method === 'POST' && $route === '/suppliers/visual-search') {
            return bridge_suppliers_visual_search($db, $actor, $body);
        }
        if ($method === 'POST' && $route === '/suppliers/extract-candidates') {
            return bridge_suppliers_extract_candidates($db, $actor, $body);
        }
        if ($method === 'GET' && preg_match('#\A/suppliers/documents/([a-zA-Z0-9_-]+)\z#', $route, $m)) {
            return bridge_supplier_doc_detail($db, $actor, $m[1]);
        }
        if ($method === 'GET' && $route === '/quote/rules') {
            return bridge_quote_rules($db, $actor, $_GET);
        }
        if ($method === 'POST' && $route === '/quote/reserve-number') {
            return bridge_quote_reserve_number($db, $actor, $body);
        }
        if ($method === 'POST' && $route === '/quote/sync') {
            return bridge_quote_sync_push($db, $actor, $body);
        }
        if ($method === 'GET' && preg_match('#\A/quote/sync/([^/]+)\z#', $route, $m)) {
            return bridge_quote_sync_status($db, $actor, rawurldecode($m[1]));
        }
        if ($method === 'GET' && $route === '/mail/accounts') {
            return bridge_mail_accounts($db, $actor);
        }
        if ($method === 'GET' && $route === '/mail/inbox') {
            return bridge_mail_inbox($db, $actor, $_GET);
        }
        if ($method === 'GET' && preg_match('#\A/mail/status/([^/]+)\z#', $route, $m)) {
            return bridge_mail_status($db, $actor, rawurldecode($m[1]));
        }
        if ($method === 'POST' && $route === '/mail/record-sync') {
            return bridge_mail_record_sync($db, $actor, $body);
        }
        if ($method === 'POST' && $route === '/followup/sync') {
            return bridge_followup_sync($db, $actor, $body);
        }
        if ($method === 'GET' && preg_match('#\A/followup/quote/([^/]+)\z#', $route, $m)) {
            return bridge_followup_verify($db, $actor, rawurldecode($m[1]));
        }
        if ($method === 'POST' && $route === '/order/one-click-import') {
            return bridge_order_one_click_import($db, $actor, $body);
        }
        if ($method === 'GET' && preg_match('#\A/order/import-status/([^/]+)\z#', $route, $m)) {
            return bridge_order_import_status($db, $actor, rawurldecode($m[1]));
        }
        throw new \ErpInputError('Unknown bridge endpoint: ' . $route, 404);
    }, $exclusive);

    bridge_audit_log(['ok' => true, 'status' => 200, 'method' => $method, 'route' => $route, 'actor' => $actorName, 'nonce' => $nonce, 'ms' => (int) round((microtime(true) - $t0) * 1000)]);
    bridge_json(200, ['ok' => true, 'data' => $data]);
} catch (\ErpInputError $e) {
    $status = ($e->httpStatus >= 400 && $e->httpStatus < 500) ? $e->httpStatus : 400;
    bridge_audit_log(['ok' => false, 'status' => $status, 'method' => $method, 'route' => $route, 'actor' => $actorName, 'nonce' => $nonce, 'err' => $e->getMessage(), 'ms' => (int) round((microtime(true) - $t0) * 1000)]);
    bridge_json($status, ['ok' => false, 'error' => $e->getMessage()]);
} catch (\Throwable $e) {
    $code = (int) $e->getCode();
    $status = ($code >= 400 && $code < 600) ? $code : 500;
    bridge_audit_log(['ok' => false, 'status' => $status, 'method' => $method, 'route' => $route, 'actor' => $actorName, 'nonce' => $nonce, 'err' => $e->getMessage(), 'ms' => (int) round((microtime(true) - $t0) * 1000)]);
    bridge_json($status, ['ok' => false, 'error' => 'Bridge internal error: ' . $e->getMessage()]);
}
