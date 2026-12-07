// Artdon AI Workflow Center — macOS 应用外壳：窗口直接打开 https://raxlio.com，网页更新后应用自动是最新版
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

fn main() {
    artdon_workflow_lib::run()
}
