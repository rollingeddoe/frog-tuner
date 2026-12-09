// 发布版在 Windows 上不弹出命令行窗口
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use tauri::Manager;

fn main() {
    tauri::Builder::default()
        .setup(|app| {
            if let Some(win) = app.get_webview_window("main") {
                // 启动时把小窗放到屏幕右下角，像桌面小组件一样
                if let Ok(Some(monitor)) = win.current_monitor() {
                    if let Ok(size) = win.outer_size() {
                        let scale = monitor.scale_factor();
                        let screen = monitor.size();
                        let origin = monitor.position();
                        let right = (24.0 * scale) as i32;
                        let bottom = (110.0 * scale) as i32; // 给程序坞 / 任务栏留出位置
                        let x = origin.x + screen.width as i32 - size.width as i32 - right;
                        let y = origin.y + screen.height as i32 - size.height as i32 - bottom;
                        let _ = win.set_position(tauri::PhysicalPosition::new(x, y.max(origin.y)));
                    }
                }
                let _ = win.show();
            }
            Ok(())
        })
        .run(tauri::generate_context!())
        .expect("error while running Frog Tuner");
}
