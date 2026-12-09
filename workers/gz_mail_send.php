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

require_once '/www/server/artdon_runtime/new_erp/services/mail/current/service/bootstrap.php';

use Artdon\Centers\Mail\MailConfig;
use Artdon\Centers\Mail\MailSmtp;

$cfg = new MailConfig();
$mode = (string) ($input['mode'] ?? 'list_accounts');

if ($mode === 'list_accounts') {
    $db = erp_db();
    $userNames = [];
    foreach (\erp_query($db, "SELECT id, display_name, username FROM users")->fetchAll(PDO::FETCH_ASSOC) as $u) {
        $userNames[(int) $u['id']] = trim((string) ($u['display_name'] ?: $u['username']));
    }
    $out = [];
    foreach ($cfg->indexAccounts() as $id => $a) {
        $uid = (int) ($a['owner_user_id'] ?? 0);
        $email = trim((string) ($a['email_address'] ?? ''));
        if ($email === '') {
            continue;
        }
        $ownerName = $userNames[$uid] ?? '';
        $disp = trim((string) ($a['display_name'] ?? ($a['label'] ?? ''))) ?: $ownerName;
        $out[] = [
            'gz_account_id' => (string) $id,
            'email' => $email,
            'display_name' => $disp,
            'gz_owner_name' => $ownerName,
            'smtp_host' => (string) ($a['smtp_host'] ?? ''),
            'smtp_port' => (int) ($a['smtp_port'] ?? 465),
            'smtp_secure' => (string) ($a['smtp_secure'] ?? 'ssl'),
        ];
    }
    echo json_encode(['ok' => true, 'accounts' => $out], JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES) . "\n";
    exit(0);
}

if ($mode === 'send') {
    $accId = (string) ($input['gz_account_id'] ?? '');
    $accounts = $cfg->indexAccounts();
    if ($accId === '' || !isset($accounts[$accId])) {
        echo json_encode(['ok' => false, 'error' => 'Guangzhou mailbox not found or disabled: ' . $accId], JSON_UNESCAPED_UNICODE) . "\n";
        exit(0);
    }
    $account = $accounts[$accId];
    $to = trim((string) ($input['to_email'] ?? ''));
    $subject = trim((string) ($input['subject'] ?? 'Artdon Lighting'));
    $text = (string) ($input['body'] ?? '');
    $html = (string) ($input['html_body'] ?? '');
    $fromName = trim((string) ($input['from_name'] ?? 'Artdon Lighting'));
    $fromEmail = (string) $account['email_address'];
    $cardB64 = trim((string) ($input['card_png_b64'] ?? ''));
    $cardBytes = $cardB64 !== '' ? base64_decode($cardB64, true) : false;

    $dom = str_contains($fromEmail, '@') ? explode('@', $fromEmail, 2)[1] : 'artdon.cn';
    $msgId = sprintf('<%s.%s@%s>', bin2hex(random_bytes(8)), (string) time(), $dom);
    $bRel = '=_rel_' . bin2hex(random_bytes(10));
    $bAlt = '=_alt_' . bin2hex(random_bytes(10));

    $encSubj = '=?UTF-8?B?' . base64_encode($subject) . '?=';
    $encFrom = $fromName !== '' ? ('=?UTF-8?B?' . base64_encode($fromName) . '?= <' . $fromEmail . '>') : $fromEmail;
    $htmlFinal = $cardBytes ? str_replace('__ARTDON_CARD_CID__', 'cid:artdon_card', $html) : str_replace('__ARTDON_CARD_CID__', '', $html);

    $hdr = [
        'Date: ' . date('r'),
        'From: ' . $encFrom,
        'To: <' . $to . '>',
        'Subject: ' . $encSubj,
        'Message-ID: ' . $msgId,
    ];
    // 可选：回复客户时接在原邮件往来下面（只保留 <...> 形式的 ID，去掉换行，防止邮件头注入）
    $cleanIds = static function (string $v): string {
        preg_match_all('/<[A-Za-z0-9._%+\-=$!#&*\/?^`{|}~]+@[A-Za-z0-9.\-]+>/', $v, $m);
        return implode(' ', array_slice(array_unique($m[0]), -20));
    };
    $inReplyTo = $cleanIds((string) ($input['in_reply_to'] ?? ''));
    $references = $cleanIds((string) ($input['references'] ?? ''));
    if ($inReplyTo !== '') {
        $hdr[] = 'In-Reply-To: ' . explode(' ', $inReplyTo)[0];
        $hdr[] = 'References: ' . ($references !== '' ? $references : $inReplyTo);
    }
    $hdr = array_merge($hdr, [
        'MIME-Version: 1.0',
        'Content-Type: multipart/related; boundary="' . $bRel . '"',
    ]);
    $parts = [
        "--{$bRel}",
        'Content-Type: multipart/alternative; boundary="' . $bAlt . '"',
        '',
        "--{$bAlt}",
        'Content-Type: text/plain; charset=UTF-8',
        'Content-Transfer-Encoding: base64',
        '',
        chunk_split(base64_encode($text)),
        "--{$bAlt}",
        'Content-Type: text/html; charset=UTF-8',
        'Content-Transfer-Encoding: base64',
        '',
        chunk_split(base64_encode($htmlFinal)),
        "--{$bAlt}--",
    ];
    if ($cardBytes !== false && strlen($cardBytes) > 100) {
        $parts = array_merge($parts, [
            "--{$bRel}",
            'Content-Type: image/png; name="Artdon_Lighting_Spec_Card.png"',
            'Content-Transfer-Encoding: base64',
            'Content-ID: <artdon_card>',
            'Content-Disposition: inline; filename="Artdon_Lighting_Spec_Card.png"',
            '',
            chunk_split(base64_encode($cardBytes)),
        ]);
    }
    $parts[] = "--{$bRel}--";
    $mime = implode("\r\n", $hdr) . "\r\n\r\n" . implode("\r\n", $parts) . "\r\n";

    try {
        $receipt = (new MailSmtp($cfg))->send($account, [$to], $mime);
        echo json_encode(['ok' => true, 'message_id' => $msgId, 'receipt' => trim($receipt)], JSON_UNESCAPED_UNICODE) . "\n";
    } catch (Throwable $e) {
        echo json_encode(['ok' => false, 'message_id' => $msgId, 'error' => mb_substr($e->getMessage(), 0, 220, 'UTF-8')], JSON_UNESCAPED_UNICODE) . "\n";
    }
    exit(0);
}

echo json_encode(['ok' => false, 'error' => 'Unknown mode'], JSON_UNESCAPED_UNICODE) . "\n";
