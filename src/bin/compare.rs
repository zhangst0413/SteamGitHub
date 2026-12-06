use reqwest::Client;
use serde_json::json;
use std::env;
use std::fs;
use std::path::PathBuf;
use std::process::id;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Arc;
use std::time::Duration;
use steamgithub::dns::Resolver;
use steamgithub::forwarder;
use tokio::time::sleep;

const TARGETS: [&str; 3] = [
    "https://github.com/",
    "https://github.com/zhangst0413/SteamGitHub",
    "https://github.com/zhangst0413/SteamGitHub/tree/develop",
];

fn arg(name: &str, default: &str) -> String {
    let args: Vec<String> = env::args().collect();
    args.iter()
        .position(|arg| arg == name)
        .and_then(|index| args.get(index + 1))
        .cloned()
        .unwrap_or_else(|| default.into())
}

#[cfg(windows)]
fn memory_mb() -> (f64, f64) {
    use windows_sys::Win32::System::ProcessStatus::{
        GetProcessMemoryInfo, PROCESS_MEMORY_COUNTERS_EX,
    };
    use windows_sys::Win32::System::Threading::{OpenProcess, PROCESS_QUERY_LIMITED_INFORMATION};

    unsafe {
        let handle = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, 0, id());
        if handle.is_null() {
            return (0.0, 0.0);
        }
        let mut counters: PROCESS_MEMORY_COUNTERS_EX = std::mem::zeroed();
        let size = std::mem::size_of::<PROCESS_MEMORY_COUNTERS_EX>() as u32;
        if GetProcessMemoryInfo(handle, &mut counters as *mut _ as *mut _, size) == 0 {
            return (0.0, 0.0);
        }
        (
            counters.WorkingSetSize as f64 / 1024.0 / 1024.0,
            counters.PrivateUsage as f64 / 1024.0 / 1024.0,
        )
    }
}

#[cfg(not(windows))]
fn memory_mb() -> (f64, f64) {
    (0.0, 0.0)
}

async fn probe(client: &Client, url: &str) -> (bool, u128, String) {
    let start = std::time::Instant::now();
    match client.get(url).send().await {
        Ok(response) if response.status().is_success() => {
            (true, start.elapsed().as_millis(), String::new())
        }
        Ok(response) => (
            false,
            start.elapsed().as_millis(),
            format!("HTTP {}", response.status()),
        ),
        Err(error) => (false, start.elapsed().as_millis(), error.to_string()),
    }
}

fn percentile(mut values: Vec<u128>, pct: f64) -> u128 {
    if values.is_empty() {
        return 0;
    }
    values.sort_unstable();
    let index = ((values.len() - 1) as f64 * pct).round() as usize;
    values[index.min(values.len() - 1)]
}

#[tokio::main]
async fn main() -> Result<(), Box<dyn std::error::Error>> {
    let duration: u64 = arg("--duration", "900").parse()?;
    let interval: u64 = arg("--interval", "2").parse()?;
    let rounds: u64 = arg("--rounds", "5").parse()?;
    let block = duration / (2 * rounds);

    let resolver = Arc::new(Resolver::new()?);
    let shutdown = Arc::new(AtomicBool::new(false));
    let server = tokio::spawn(forwarder::run(resolver.clone(), shutdown.clone()));

    let direct = Client::builder()
        .no_proxy()
        .timeout(Duration::from_secs(12))
        .build()?;
    let hosts = Client::builder()
        .no_proxy()
        .timeout(Duration::from_secs(12))
        .resolve("github.com", "127.0.0.1:443".parse()?)
        .build()?;

    let mut samples = Vec::new();
    let mut memory = Vec::new();
    let start = std::time::Instant::now();
    let mut slot = 0u64;
    for round in 0..rounds {
        let modes = if round % 2 == 0 {
            ["direct", "hosts"]
        } else {
            ["hosts", "direct"]
        };
        for mode in modes {
            slot += 1;
            let deadline = start + Duration::from_secs(slot * block);
            let url = TARGETS[(slot as usize - 1) % TARGETS.len()];
            while std::time::Instant::now() < deadline
                && std::time::Instant::now() < start + Duration::from_secs(duration)
            {
                let client = if mode == "hosts" { &hosts } else { &direct };
                let (ok, ms, error) = probe(client, url).await;
                samples.push(json!({
                    "mode": mode,
                    "ok": ok,
                    "ms": ms,
                    "error": error,
                    "t": start.elapsed().as_secs_f64(),
                }));
                let (working, private) = memory_mb();
                memory.push(json!({"t": start.elapsed().as_secs_f64(), "working_mb": working, "private_mb": private}));
                sleep(Duration::from_secs(interval)).await;
            }
        }
    }
    shutdown.store(true, Ordering::Relaxed);
    server.abort();

    let reports = PathBuf::from("reports");
    fs::create_dir_all(&reports)?;
    fs::write(
        reports.join("hosts_comparison_raw.json"),
        serde_json::to_string_pretty(&json!({"samples": samples, "memory": memory}))?,
    )?;

    let mut lines = vec![
        "# hosts 加速效果对比".to_string(),
        String::new(),
        format!("- 总时长：{duration} 秒"),
    ];
    for mode in ["direct", "hosts"] {
        let times: Vec<u128> = samples
            .iter()
            .filter(|sample| sample["mode"] == mode && sample["ok"] == true)
            .map(|sample| sample["ms"].as_u64().unwrap_or(0) as u128)
            .collect();
        let total = samples
            .iter()
            .filter(|sample| sample["mode"] == mode)
            .count();
        lines.push(format!(
            "- {mode}: {}/{}，平均 {} ms，P95 {} ms",
            times.len(),
            total,
            if times.is_empty() {
                0
            } else {
                times.iter().sum::<u128>() / times.len() as u128
            },
            percentile(times, 0.95),
        ));
    }
    fs::write(reports.join("HOSTS_COMPARISON.md"), lines.join("\n") + "\n")?;
    println!("wrote reports");
    Ok(())
}
