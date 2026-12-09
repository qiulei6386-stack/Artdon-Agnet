# raxlio.com 告警

告警发到 **WhatsApp**。通道按主备顺序尝试，前一个失败才用下一个：

1. **WhatsApp 官方 Cloud API**：复用系统里的 WhatsApp 企业号连接（需要已启用、有 Access Token），告警设置里填接收号码。
   配置审核通过的提醒模板后不受 24 小时会话窗口限制；没有模板时只能在对方 24 小时内给企业号发过消息时送达。
2. **WhatsApp CallMeBot**（备用）：用自己的 WhatsApp 从 CallMeBot 拿到 apikey 即可，不需要企业号；消息经过第三方服务器，免费服务不保证送达。
3. **群机器人 Webhook**（可选）：企业微信 / 钉钉 / 飞书 / 通用 JSON。

告警内容只有系统状态和数量，不含客户资料。同一轮检查里的多条变化合并成一条消息。

| 层 | 在哪里运行 | 检查什么 | 频率 |
|---|---|---|---|
| 应用 | API 进程里的调度器（`backend/app/alerts.py`） | 广州 CRM / 报价同步失败或卡住、开发信发送失败、发信邮箱报错、客户搜索失败、背调失败、模型调用连续出错、广州链路离线；外加**每日待办摘要** | 每 5 分钟；摘要每天一次 |
| 服务器 | 主机 systemd 定时器（`deploy/alert/raxlio-watchdog.py`） | API 是否正常（本机直连 API 必须 200，且网站入口 nginx/HTTPS 有响应、不是 5xx；连续 2 次失败才算。网站有 IP 白名单，服务器自己访问会得到 403，算正常）、三个容器、磁盘 ≥ 85%、每日备份失败或超过 26 小时没跑、TLS 证书剩余 < 14 天 | 每 5 分钟 |

- 只在状态变化时发：触发发一次，仍未恢复会再提醒（应用 12 小时、服务器 6 小时），恢复时发「已恢复」
- 所有告警记录在 `ops_alert_events` 表，系统后台「系统与模型 → 告警通知」可以看到最近 20 条
- 告警关闭或没有可用通道时什么都不发；开启后第一次检查会把当前存在的问题发出来

## 设置（在网页里）

系统后台 → 系统与模型 → 告警通知（需要「模型与系统配置」权限）：

1. **CallMeBot**：按页面里「怎么拿到 apikey」的步骤，用你的 WhatsApp 给 CallMeBot 发授权语句，把收到的 apikey 和你的号码填上
2. **官方通道**：先在 WhatsApp 控制台连好 Cloud API；在 Meta WhatsApp Manager 新建模板 `artdon_alert`（类别 Utility，语言 zh_CN，正文 `Artdon 系统提醒：{{1}}`），审核通过后填模板名和接收号码
3. 勾选「开启告警」→ 保存 → 「逐个通道发送测试」，每个通道单独显示是否送达

CallMeBot apikey 和 Webhook 地址只保存在服务器，页面只显示末尾 4 位。

## 安装服务器看门狗（只从已合并的 main 部署）

```bash
sudo install -m 0750 raxlio-watchdog.py /usr/local/sbin/
sudo install -m 0644 raxlio-watchdog.service raxlio-watchdog.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now raxlio-watchdog.timer
sudo /usr/bin/python3 /usr/local/sbin/raxlio-watchdog.py --dry-run   # 只看检查结果，不发送
```

看门狗从数据库读取通道设置，缓存到 `/var/lib/raxlio-watchdog/config.json`（仅 root 可读；WhatsApp 令牌仍是加密状态），所以数据库容器挂了也能发出告警。官方通道的令牌在发送时用 `/data/secrets/backend.env` 里的 JWT_SECRET 和系统 `openssl` 在本机解密。

## 常用命令

```bash
systemctl list-timers raxlio-watchdog.timer
sudo journalctl -u raxlio-watchdog.service -n 30 -o cat
sudo cat /var/lib/raxlio-watchdog/state.json
```
