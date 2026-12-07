// 应用只负责提供原生窗口，界面与数据全部来自 raxlio.com（不在本机保存任何密钥）
pub fn run() {
    tauri::Builder::default()
        .run(tauri::generate_context!())
        .expect("启动 Artdon AI Workflow 失败");
}
