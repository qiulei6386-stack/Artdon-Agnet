## 变更摘要 (Summary)
- **执行 Agent**: <!-- Gemini / Claude / Codex / Human -->
- **变更内容**:

## 合并与部署检查清单 (PR-Only Checklist)
- [ ] 分支基于最新 `origin/main` 创建，合并前已同步解决所有冲突
- [ ] 无 `<<<<<<<` / `=======` / `>>>>>>>` 冲突标记
- [ ] 所有活跃代码文件（`.py`/`.php`/`.sql`/`.js`/`.html`/`.css`，不含 `dev/` 与 `*backup*`）均 **≤ 350 行**
- [ ] 语法与编译校验通过（`python3 -m py_compile`、`node --check`）
- [ ] 未改动广州 ERP 既有 PHP/Nginx/MySQL 代码，无敏感密钥泄露
- [ ] **已确认：仅在本 PR 合并进 `main` 后，再从已合并的 `main` 部署生产**
