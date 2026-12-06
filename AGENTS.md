# Multi-Agent Collaboration & PR-Only Workflow (Gemini / Claude / Codex)

**强制规则 · MANDATORY FOR ALL AI AGENTS (Gemini / Antigravity, Claude Code, Codex)**

为避免多个 Agent 同时修改导致分支覆盖或遗漏，本仓库所有代码改动必须严格遵守 **PR-Only（只通过 Pull Request 合并 `main`）** 工作流：

## 1. 禁止直接提交或推送 `main` (Never commit or push directly to `main`)
1. 开始任何任务前，先同步最新主干并新建特性分支：
   ```bash
   git fetch origin
   git checkout -b <agent>/<topic> origin/main   # 例: gemini/crm-fix, claude/gpt-agent, codex/ui-tweak
   ```
2. 禁止在本地 `main` 直接开发并 `git push origin main`。仓库已启用 `.githooks/pre-push` 拦截直接向 `refs/heads/main` 推送。

## 2. 必须创建 PR 并完成合并 (Always Open & Merge a Pull Request)
1. 开发与测试完成后，将分支推送到远端：`git push -u origin <agent>/<topic>`。
2. 创建针对 `main` 的 GitHub Pull Request（填写 `.github/PULL_REQUEST_TEMPLATE.md`）。
3. 若提交 PR 后 `origin/main` 有新提交，必须先 `git fetch origin && git merge origin/main`（或 rebase）在分支内解决冲突，确保保留双方功能后再更新 PR。
4. 确认 `.githooks/pre-push`（冲突标记、≤350 行、语法）全部通过后，将 PR **合并进 `main`**。**禁止只留在独立分支或 worktree 而不合并 PR。**

## 3. 仅允许从已合并的 `main` 部署生产 (Deploy ONLY from Merged `main`)
- 严禁把未合并的特性分支或 worktree（如 `soulighting-discovery`）直接部署到东京生产环境（`artdon-agent` / `https://raxlio.com`）或广州服务器（`tencent-erp`）。
- 必须等 PR 合并进 `main` 后，执行：
  ```bash
  git checkout main && git pull --ff-only origin main
  ```
  再从该已合并 `main` 提交部署并完成线上验证。

## 4. 项目硬性护栏 (Hard Project Guardrails)
- **单文件行数上限**：所有活跃代码文件（`.py`、`.php`、`.sql`、`.js`、`.html`、`.css`，不含 `dev/` 与 `*-backup*`）严格 **≤ 350 行**。
- **广州 ERP 零侵入**：禁止修改广州服务器既有 ERP PHP / Nginx / MySQL 代码；同步逻辑仅限隔离目录 `workers/` 与 `/opt/artdon-ai-sync/`。
- **零密钥泄露**：严禁提交或输出 `.env`、密码、Token 等敏感信息。
- **共享 Git Hook**：首次检出或新开 worktree 时确认执行 `git config core.hooksPath .githooks`。
