//! GeneKin Tauri v2 桌面外壳：负责原生窗口、文件选择对话框与本机 FastAPI Sidecar 托管。

use std::net::TcpStream;
use std::path::PathBuf;
use std::process::{Child, Command};
use std::sync::Mutex;
use tauri::{Manager, RunEvent};

struct BackendState {
    url: String,
    child: Mutex<Option<Child>>,
}

#[tauri::command]
fn get_backend_url(state: tauri::State<'_, BackendState>) -> String {
    state.url.clone()
}

fn backend_is_listening(port: u16) -> bool {
    TcpStream::connect(("127.0.0.1", port)).is_ok()
}

fn resolve_python_binary() -> Option<PathBuf> {
    if let Ok(env_py) = std::env::var("GENEKIN_PYTHON") {
        let p = PathBuf::from(env_py);
        if p.is_file() {
            return Some(p);
        }
    }
    let rel = PathBuf::from("../../backend/.venv/bin/python");
    if rel.is_file() {
        return Some(rel);
    }
    // 双击打包后的 .app 时工作目录不在源码树，使用编译期定位的仓库内隔离 venv
    let manifest_dir = PathBuf::from(env!("CARGO_MANIFEST_DIR"));
    if let Some(repo_root) = manifest_dir
        .parent()
        .and_then(|p| p.parent())
        .and_then(|p| p.parent())
    {
        let bundled_dev_venv = repo_root.join("backend/.venv/bin/python");
        if bundled_dev_venv.is_file() {
            return Some(bundled_dev_venv);
        }
    }
    None
}

fn try_spawn_local_backend(port: u16) -> Option<Child> {
    if backend_is_listening(port) {
        return None;
    }
    let python_bin = resolve_python_binary()?;
    Command::new(python_bin)
        .args(["-m", "genekin"])
        .env("GENEKIN_PORT", port.to_string())
        .spawn()
        .ok()
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let port: u16 = std::env::var("GENEKIN_PORT")
        .ok()
        .and_then(|v| v.parse().ok())
        .unwrap_or(18421);
    let url = format!("http://127.0.0.1:{port}");
    let spawned = try_spawn_local_backend(port);

    let app = tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .manage(BackendState {
            url,
            child: Mutex::new(spawned),
        })
        .invoke_handler(tauri::generate_handler![get_backend_url])
        .build(tauri::generate_context!())
        .expect("error while building GeneKin Tauri application");

    app.run(|app_handle, event| {
        if let RunEvent::Exit = event {
            if let Some(state) = app_handle.try_state::<BackendState>() {
                if let Ok(mut guard) = state.child.lock() {
                    if let Some(mut child) = guard.take() {
                        let _ = child.kill();
                    }
                }
            }
        }
    });
}
