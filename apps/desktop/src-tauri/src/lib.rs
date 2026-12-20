//! GeneKin Tauri v2 桌面外壳：负责原生窗口、文件选择对话框与自包含 FastAPI Sidecar 托管。

use std::fs::{self, OpenOptions};
use std::net::TcpStream;
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;
use tauri::{Manager, RunEvent};

#[cfg(target_os = "windows")]
use std::os::windows::process::CommandExt;

struct BackendState {
    url: String,
    child: Mutex<Option<Child>>,
}

struct ResolvedRuntime {
    python_bin: PathBuf,
    bundled_bin_dir: Option<PathBuf>,
    bundled_examples_dir: Option<PathBuf>,
    mode: &'static str,
}

#[tauri::command]
fn get_backend_url(state: tauri::State<'_, BackendState>) -> String {
    state.url.clone()
}

fn backend_is_listening(port: u16) -> bool {
    TcpStream::connect(("127.0.0.1", port)).is_ok()
}

fn python_rel_candidates() -> &'static [&'static str] {
    #[cfg(target_os = "windows")]
    {
        &["runtime/python/python.exe", "runtime/python.exe"]
    }
    #[cfg(not(target_os = "windows"))]
    {
        &[
            "runtime/python/bin/python3",
            "runtime/python/bin/python3.12",
            "runtime/python/bin/python",
        ]
    }
}

fn resolve_bundled_runtime(resource_dir: Option<&Path>) -> Option<ResolvedRuntime> {
    let res = resource_dir?;
    // Tauri v2 可能保留 resources/ 子目录或平铺到 resource_dir 根部，两种均探测
    let bases = [res.join("resources"), res.to_path_buf()];
    for base in bases {
        for rel in python_rel_candidates() {
            let py = base.join(rel);
            if py.is_file() {
                let bin_dir = base.join("bin");
                let examples_dir = base.join("examples");
                return Some(ResolvedRuntime {
                    python_bin: py,
                    bundled_bin_dir: bin_dir.is_dir().then_some(bin_dir),
                    bundled_examples_dir: examples_dir.is_dir().then_some(examples_dir),
                    mode: "bundled",
                });
            }
        }
    }
    None
}

fn resolve_dev_runtime() -> Option<ResolvedRuntime> {
    if let Ok(env_py) = std::env::var("GENEKIN_PYTHON") {
        let p = PathBuf::from(env_py);
        if p.is_file() {
            return Some(ResolvedRuntime {
                python_bin: p,
                bundled_bin_dir: None,
                bundled_examples_dir: None,
                mode: "dev",
            });
        }
    }
    #[cfg(target_os = "windows")]
    let venv_rel = "backend/.venv/Scripts/python.exe";
    #[cfg(not(target_os = "windows"))]
    let venv_rel = "backend/.venv/bin/python";

    let rel = PathBuf::from("../..").join(venv_rel);
    if rel.is_file() {
        return Some(ResolvedRuntime {
            python_bin: rel,
            bundled_bin_dir: None,
            bundled_examples_dir: None,
            mode: "dev",
        });
    }
    // 双击开发构建 .app 时工作目录不在源码树，使用编译期定位的仓库内隔离 venv
    let manifest_dir = PathBuf::from(env!("CARGO_MANIFEST_DIR"));
    if let Some(repo_root) = manifest_dir
        .parent()
        .and_then(|p| p.parent())
        .and_then(|p| p.parent())
    {
        let bundled_dev_venv = repo_root.join(venv_rel);
        if bundled_dev_venv.is_file() {
            return Some(ResolvedRuntime {
                python_bin: bundled_dev_venv,
                bundled_bin_dir: None,
                bundled_examples_dir: None,
                mode: "dev",
            });
        }
    }
    None
}

fn open_backend_log() -> Option<fs::File> {
    let base = std::env::var_os("GENEKIN_DATA_DIR")
        .map(PathBuf::from)
        .or_else(|| {
            std::env::var_os("HOME")
                .or_else(|| std::env::var_os("USERPROFILE"))
                .map(|h| PathBuf::from(h).join(".genekin"))
        })?;
    let log_dir = base.join("logs");
    fs::create_dir_all(&log_dir).ok()?;
    OpenOptions::new()
        .create(true)
        .append(true)
        .open(log_dir.join("backend.log"))
        .ok()
}

fn try_spawn_local_backend(port: u16, resource_dir: Option<&Path>) -> Option<Child> {
    if backend_is_listening(port) {
        return None;
    }
    let runtime = resolve_bundled_runtime(resource_dir).or_else(resolve_dev_runtime)?;
    let mut cmd = Command::new(&runtime.python_bin);
    cmd.args(["-m", "genekin"])
        .env("GENEKIN_PORT", port.to_string())
        .env("GENEKIN_RUNTIME_MODE", runtime.mode)
        .env("PYTHONNOUSERSITE", "1")
        .env("PYTHONDONTWRITEBYTECODE", "1");

    if let Some(ref bin_dir) = runtime.bundled_bin_dir {
        cmd.env("GENEKIN_BUNDLED_BIN", bin_dir);
        let sep = if cfg!(target_os = "windows") { ";" } else { ":" };
        let merged_path = match std::env::var("PATH") {
            Ok(old) if !old.is_empty() => format!("{}{sep}{old}", bin_dir.display()),
            _ => bin_dir.display().to_string(),
        };
        cmd.env("PATH", merged_path);
    }
    if let Some(ref ex_dir) = runtime.bundled_examples_dir {
        cmd.env("GENEKIN_EXAMPLES_DIR", ex_dir);
    }

    if let Some(log_file) = open_backend_log() {
        if let Ok(err_file) = log_file.try_clone() {
            cmd.stdout(Stdio::from(log_file));
            cmd.stderr(Stdio::from(err_file));
        }
    }

    #[cfg(target_os = "windows")]
    {
        // CREATE_NO_WINDOW：Windows 桌面端后台启动 Python 时不弹黑色控制台窗口
        cmd.creation_flags(0x0800_0000);
    }

    cmd.spawn().ok()
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let port: u16 = std::env::var("GENEKIN_PORT")
        .ok()
        .and_then(|v| v.parse().ok())
        .unwrap_or(18421);
    let url = format!("http://127.0.0.1:{port}");

    let app = tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .setup(move |app| {
            let res_dir = app.path().resource_dir().ok();
            let spawned = try_spawn_local_backend(port, res_dir.as_deref());
            app.manage(BackendState {
                url,
                child: Mutex::new(spawned),
            });
            Ok(())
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
