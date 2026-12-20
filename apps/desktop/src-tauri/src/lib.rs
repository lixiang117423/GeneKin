//! GeneKin Tauri v2 桌面外壳：负责窗口生命周期与本机 FastAPI Sidecar 托管。

use std::net::TcpStream;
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

fn try_spawn_local_backend(port: u16) -> Option<Child> {
    if backend_is_listening(port) {
        return None;
    }
    let python_bin = std::env::var("GENEKIN_PYTHON").ok().or_else(|| {
        let candidate = std::path::PathBuf::from("../../backend/.venv/bin/python");
        if candidate.is_file() {
            Some(candidate.to_string_lossy().to_string())
        } else {
            None
        }
    })?;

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
