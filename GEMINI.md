# Gemini / Antigravity Collaboration Rules

> 本文件与 [AGENTS.md](./AGENTS.md) 保持完全一致；**所有条款对 Gemini / Antigravity 强制生效**。

## 强制 PR 与部署工作流 (Mandatory PR-Only Workflow)
1. **禁止直接提交或推送 `main`**：
   - 开始任务前必须执行 `git fetch origin && git checkout -b gemini/<topic> origin/main`。
   - 禁止在本地 `main` 分支直接修改、提交或强制推送。
2. **必须创建并合并 PR**：
   - 完成改动并通过校验后，推送 `gemini/<topic>` 到 `origin`，创建指向 `main` 的 GitHub Pull Request（使用 `.github/PULL_REQUEST_TEMPLATE.md`）。
   - 若期间 `origin/main` 更新，先在分支内合并最新 `origin/main` 解决冲突，待 `.githooks/pre-push` 与语法校验通过后合并 PR。
3. **仅允许从已合并的 `main` 部署生产**：
   - 在 PR 合并进 `main` 之前，不得将未合并代码作为最终线上版本；合并后执行 `git checkout main && git pull --ff-only origin main`，再部署到东京（`artdon-agent`）并核验。
4. **硬性护栏**：
   - 活跃代码文件（`.py`/`.php`/`.sql`/`.js`/`.html`/`.css`，排除 `dev/` 和 `*backup*`）**≤ 350 行**。
   - 禁止改动广州 ERP 既有 PHP/Nginx/MySQL 代码；严禁泄露任何密钥。
   - 确保共享 Git Hook 已启用：`git config core.hooksPath .githooks`。
