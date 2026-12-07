# Artdon AI Workflow · macOS 应用

一个很薄的 macOS 原生外壳（Tauri 2）：窗口直接打开 **https://raxlio.com**。
网页每次部署后应用里就是新版，**不需要重装**；只有外壳本身（图标、窗口、版本号）改了才需要装新的 `.dmg`。

- 通用版：Apple Silicon（M 系列）和 Intel Mac 都能用，需要 macOS 11 或更高
- 不在本机保存任何密钥；登录状态保存在应用自己的数据目录里（和浏览器一样）
- 当前未做 Apple 开发者签名（只做了 ad-hoc 签名），首次打开可能需要手动允许一次

---

## 一、安装（把下面整段交给 Antigravity 执行）

> 请在这台 Mac 上安装 Artdon AI Workflow 应用：
>
> 1. 从 GitHub 公开仓库 `qiulei6386-stack/Artdon-Agnet` 的 Releases 里，找到标签以 `mac-v` 开头的**最新**一个版本，下载 `Artdon-AI-Workflow-mac.dmg` 和 `Artdon-AI-Workflow-mac.dmg.sha256` 到 `~/Downloads`。
>    - 有 `gh` 时可以用：
>      `TAG=$(gh release list --repo qiulei6386-stack/Artdon-Agnet --limit 50 --json tagName -q '[.[]|select(.tagName|startswith("mac-v"))][0].tagName')`
>      `gh release download "$TAG" --repo qiulei6386-stack/Artdon-Agnet --pattern 'Artdon-AI-Workflow-mac.dmg*' --dir ~/Downloads --clobber`
>    - 没有 `gh` 时用 `curl` 调 `https://api.github.com/repos/qiulei6386-stack/Artdon-Agnet/releases` 找到同样的文件下载。
> 2. 校验（只比对哈希值，不依赖 .sha256 文件里记录的路径）：
>    `cd ~/Downloads && [ "$(shasum -a 256 Artdon-AI-Workflow-mac.dmg | cut -d' ' -f1)" = "$(cut -d' ' -f1 Artdon-AI-Workflow-mac.dmg.sha256)" ] && echo OK || echo MISMATCH`
>    必须显示 OK，否则停止并告诉我。
> 3. 如果 `/Applications/Artdon AI Workflow.app` 正在运行，先退出它。
> 4. 挂载并复制：`hdiutil attach ~/Downloads/Artdon-AI-Workflow-mac.dmg -nobrowse -quiet`，把挂载卷（`/Volumes/Artdon*`）里的 `Artdon AI Workflow.app` 复制到 `/Applications/`（覆盖旧版），然后 `hdiutil detach` 卸载。
> 5. 去掉下载隔离标记：`xattr -dr com.apple.quarantine "/Applications/Artdon AI Workflow.app"`
> 6. 打开：`open "/Applications/Artdon AI Workflow.app"`，确认窗口出现并显示 raxlio.com 的登录页。
> 7. 不要替我输入任何账号、密码或验证码；登录由我自己完成。
> 8. 最后告诉我：安装的版本号（标签）、sha256 校验结果、应用是否成功打开。

如果系统仍提示「无法验证开发者」：打开「系统设置 → 隐私与安全性」，在底部点「仍要打开」。

## 二、装好后请帮忙检查（目前只在 Chrome 里测过）

应用内核是 Safari 同款 WebKit，下面几项请在应用里试一下，有问题截图发回来：

1. 画布：卡片和连线是否对齐；缩放、拖动画布、拖动卡片是否正常
2. 左侧「一键排布」切换几种布局；右侧面板的折叠分区能否展开收起
3. 打开某个客户的背调报告 / A4 PDF、PPT 下载（新窗口和下载在 v0.1 可能不工作，属于已知待改进项）
4. 点击外部链接（客户官网）是否能打开
5. 关闭再打开应用后是否仍保持登录

## 三、发布新版本（开发者）

1. 修改 `src-tauri/tauri.conf.json` 和 `src-tauri/Cargo.toml` 里的 `version`
2. 走 PR 合并进 `main`
3. 在**已合并的 main** 上打标签并推送：`git tag mac-v0.1.1 && git push origin mac-v0.1.1`
4. GitHub Actions（`.github/workflows/mac-app.yml`）会在 Mac 机器上构建通用版，并把 `.dmg` 发布到 Releases

## 四、本地构建（可选，一般不需要）

需要 Xcode Command Line Tools、Rust（`rustup target add aarch64-apple-darwin x86_64-apple-darwin`）和 Node 20：

```bash
cd mac-app
npm install
npm run icon      # 从 app-icon.png 生成 src-tauri/icons/
npm run build     # 产物在 src-tauri/target/universal-apple-darwin/release/bundle/
```

`app-icon.png` 由 `app-icon-source.html` 里的 SVG 用无头 Chromium 渲染成 1024×1024 透明 PNG。
