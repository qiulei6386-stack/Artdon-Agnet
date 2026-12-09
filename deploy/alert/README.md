# raxlio.com 告警

告警分两层，共用系统后台里设置的**同一个群机器人 Webhook**（企业微信 / 钉钉 / 飞书，按地址自动识别；其它地址按通用 JSON 发送）。

| 层 | 在哪里运行 | 检查什么 | 频率 |
|---|---|---|---|
| 应用 | API 进程里的调度器（`backend/app/alerts.py`） | 广州 CRM / 报价同步失败或卡住、开发信发送失败、发信邮箱报错、客户搜索失败、背调失败、模型调用连续出错、广州链路离线；外加**每日待办摘要** | 每 5 分钟；摘要每天一次 |
| 服务器 | 主机 systemd 定时器（`deploy/alert/raxlio-watchdog.py`） | 公网能否访问 API（连续 2 次失败才算）、三个容器、磁盘 ≥ 85%、每日备份失败或超过 26 小时没跑、TLS 证书剩余 < 14 天 | 每 5 分钟 |

- 只在状态变化时发：触发发一次，仍未恢复会再提醒（应用 12 小时、服务器 6 小时），恢复时发「已恢复」
- 所有告警记录在 `ops_alert_events` 表，系统后台「系统与模型 → 告警通知」可以看到最近 20 条
- 告警关闭或没填 Webhook 时什么都不发；开启后第一次检查会把当前存在的问题发出来
- 钉钉机器人如果设置了「自定义关键词」安全设置，关键词填 `Artdon`

## 设置（在网页里）

系统后台 → 系统与模型 → 告警通知：粘贴群机器人 Webhook → 勾选「开启告警」→ 保存 → 发送测试消息。需要「模型与系统配置」权限。Webhook 完整地址只保存在服务器，页面只显示服务商和末尾 4 位。

## 安装服务器看门狗（只从已合并的 main 部署）

```bash
sudo install -m 0750 raxlio-watchdog.py /usr/local/sbin/
sudo install -m 0644 raxlio-watchdog.service raxlio-watchdog.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now raxlio-watchdog.timer
sudo /usr/bin/python3 /usr/local/sbin/raxlio-watchdog.py --dry-run   # 只看检查结果，不发送
```

看门狗从数据库读取 Webhook，并缓存到 `/var/lib/raxlio-watchdog/config.json`（仅 root 可读），所以数据库容器挂了也能发出告警。

## 常用命令

```bash
systemctl list-timers raxlio-watchdog.timer
sudo journalctl -u raxlio-watchdog.service -n 30 -o cat
sudo cat /var/lib/raxlio-watchdog/state.json
```
