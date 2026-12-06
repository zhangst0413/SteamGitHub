use std::env;
use std::process::ExitCode;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Arc;
use std::time::Duration;
use steamgithub::dns::Resolver;
use steamgithub::hosts;
use steamgithub::service;
use steamgithub::tray;
use tokio::runtime::Builder;

#[cfg(windows)]
fn elevate() -> Result<(), String> {
    use std::ffi::OsStr;
    use std::os::windows::ffi::OsStrExt;
    use windows_sys::Win32::UI::Shell::ShellExecuteW;

    fn wide(value: &OsStr) -> Vec<u16> {
        value.encode_wide().chain(std::iter::once(0)).collect()
    }

    let exe = env::current_exe().map_err(|e| e.to_string())?;
    let exe = wide(exe.as_os_str());
    let verb = wide(OsStr::new("runas"));
    let params = wide(OsStr::new("--elevated"));
    let result = unsafe {
        ShellExecuteW(
            std::ptr::null_mut(),
            verb.as_ptr(),
            exe.as_ptr(),
            params.as_ptr(),
            std::ptr::null(),
            0,
        )
    };
    if result as isize <= 32 {
        Err(format!("UAC 提权失败：{result:?}"))
    } else {
        Ok(())
    }
}

#[cfg(not(windows))]
fn elevate() -> Result<(), String> {
    Err("当前平台不支持 UAC 提权".into())
}

fn start_service() -> Result<(Resolver, Arc<AtomicBool>, tokio::runtime::Runtime), String> {
    let resolver = Arc::new(Resolver::new()?);
    let shutdown = Arc::new(AtomicBool::new(false));
    let runtime = Builder::new_multi_thread()
        .enable_all()
        .build()
        .map_err(|e| e.to_string())?;
    let task_resolver = resolver.clone();
    let task_shutdown = shutdown.clone();
    runtime.spawn(async move { service::run(task_resolver, task_shutdown).await });
    Ok(((*resolver).clone(), shutdown, runtime))
}

fn serve() -> ExitCode {
    if !hosts::is_admin() && elevate().is_ok() {
        return ExitCode::SUCCESS;
    }
    let Ok((resolver, shutdown, runtime)) = start_service() else {
        return ExitCode::FAILURE;
    };
    if let Err(error) = hosts::apply() {
        eprintln!("{error}");
        shutdown.store(true, Ordering::Relaxed);
        runtime.shutdown_timeout(Duration::from_secs(2));
        return ExitCode::FAILURE;
    }
    println!("hosts acceleration running (Ctrl+C to stop)");
    match runtime.block_on(async {
        tokio::signal::ctrl_c().await?;
        Ok::<(), std::io::Error>(())
    }) {
        Ok(()) => {}
        Err(error) => eprintln!("{error}"),
    }
    shutdown.store(true, Ordering::Relaxed);
    hosts::restore();
    runtime.shutdown_timeout(Duration::from_secs(2));
    let _ = resolver;
    ExitCode::SUCCESS
}

fn tray() -> ExitCode {
    let Ok((_resolver, shutdown, runtime)) = start_service() else {
        return ExitCode::FAILURE;
    };
    if let Err(error) = hosts::apply() {
        eprintln!("{error}");
        shutdown.store(true, Ordering::Relaxed);
        runtime.shutdown_timeout(Duration::from_secs(2));
        return ExitCode::FAILURE;
    }

    let flag = shutdown.clone();
    let result = tray::run(shutdown.clone(), move || {
        hosts::restore();
        flag.store(true, Ordering::Relaxed);
    });

    shutdown.store(true, Ordering::Relaxed);
    hosts::restore();
    runtime.shutdown_timeout(Duration::from_secs(2));
    match result {
        Ok(()) => ExitCode::SUCCESS,
        Err(error) => {
            eprintln!("{error}");
            ExitCode::FAILURE
        }
    }
}

fn main() -> ExitCode {
    let elevated = env::args().any(|arg| arg == "--elevated");
    let action = env::args().nth(1);

    match action.as_deref() {
        Some("--status") => {
            let (enabled, entries) = hosts::status();
            println!(
                "hosts={} entries={}",
                if enabled { "enabled" } else { "disabled" },
                entries.join(",")
            );
            ExitCode::SUCCESS
        }
        Some("--test") => {
            let Ok(resolver) = Resolver::new() else {
                return ExitCode::FAILURE;
            };
            let runtime = Builder::new_current_thread().enable_all().build().unwrap();
            match runtime.block_on(resolver.test()) {
                Ok(()) => ExitCode::SUCCESS,
                Err(error) => {
                    eprintln!("{error}");
                    ExitCode::FAILURE
                }
            }
        }
        Some("--serve") => serve(),
        Some("--elevated") | None if elevated || hosts::is_admin() => tray(),
        None => match elevate() {
            Ok(()) => ExitCode::SUCCESS,
            Err(error) => {
                eprintln!("{error}");
                ExitCode::FAILURE
            }
        },
        Some(other) => {
            eprintln!("Usage: steamgithub [--status|--test|--serve]");
            eprintln!("Unknown argument: {other}");
            ExitCode::FAILURE
        }
    }
}
