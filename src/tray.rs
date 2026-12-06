use std::env;
use std::error::Error;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Arc;
use tray_icon::menu::{Menu, MenuEvent, MenuItem};
use tray_icon::{Icon, TrayIconBuilder};

fn icon_path() -> PathBuf {
    if let Ok(exe) = env::current_exe() {
        let path = exe
            .parent()
            .unwrap_or(Path::new("."))
            .join("build")
            .join("tray.ico");
        if path.exists() {
            return path;
        }
    }
    PathBuf::from("build/tray.ico")
}

pub fn run(shutdown: Arc<AtomicBool>, cleanup: impl FnOnce()) -> Result<(), Box<dyn Error>> {
    let icon = Icon::from_path(icon_path(), Some((32, 32)))?;
    let menu = Menu::new();
    let quit = MenuItem::new("退出并关闭加速", true, None);
    menu.append(&quit)?;

    let _tray = TrayIconBuilder::new()
        .with_icon(icon)
        .with_tooltip("SteamGitHub（加速中）")
        .with_menu(Box::new(menu))
        .build()?;

    for event in MenuEvent::receiver() {
        if event.id == quit.id() {
            shutdown.store(true, Ordering::Relaxed);
            cleanup();
            break;
        }
    }
    Ok(())
}
