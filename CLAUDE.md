# Claude Code Collaboration Rules

> 本文件与 [AGENTS.md](./AGENTS.md) 保持完全一致；**所有条款对 Claude Code 强制生效**。

## 强制 PR 与部署工作流 (Mandatory PR-Only Workflow)
1. **禁止直接提交或推送 `main`**：
   - 开始任务前必须执行 `git fetch origin && git checkout -b claude/<topic> origin/main`（即使使用 `git worktree`如 `soulighting-discovery`，也必须基于最新 `origin/main` 拉分支）。
2. **必须创建并合并 PR**：
   - 功能完成后必须 `git push -u origin claude/<topic>`，在 GitHub 创建指向 `main` 的 PR，确认 `.githooks/pre-push` 与语法检查通过后，将 **PR 合并进 `main`**，再清理临时分支。
   - **禁止**在未开 PR 或未合并进 `main` 的情况下停止或仅保留在 `feat/*` 分支。
3. **禁止直接部署未合并分支 / Worktree**：
   - 严禁直接从未合并的分支或 worktree 部署到 `artdon-agent`（`https://raxlio.com`）或 `tencent-erp`。
   - 必须在 PR 合并进 `main` 后，切换回 `main` 执行 `git pull --ff-only origin main`，仅从已合并的 `main` 部署。
4. **硬性护栏**：
   - 活跃代码文件（`.py`/`.php`/`.sql`/`.js`/`.html`/`.css`，排除 `dev/` 和 `*backup*`）**≤ 350 行**。
   - 禁止改动广州 ERP 既有 PHP/Nginx/MySQL 代码；严禁泄露任何密钥。
   - 确保共享 Git Hook 已启用：`git config core.hooksPath .githooks`。
