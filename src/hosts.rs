use std::env;
use std::fs;
use std::io;
use std::path::PathBuf;

const START: &str = "# SteamGitHub Start";
const END: &str = "# SteamGitHub End";
const BACKUP_START: &str = "# SteamGitHub Backup Start";
const BACKUP_END: &str = "# SteamGitHub Backup End";
const MANAGED: [&str; 2] = ["github.com", "www.github.com"];

#[cfg(windows)]
pub fn is_admin() -> bool {
    unsafe { windows_sys::Win32::UI::Shell::IsUserAnAdmin() != 0 }
}

#[cfg(not(windows))]
pub fn is_admin() -> bool {
    false
}

fn hosts_path() -> PathBuf {
    let root = env::var_os("WINDIR")
        .map(PathBuf::from)
        .unwrap_or_else(|| "C:\\Windows".into());
    root.join("System32")
        .join("drivers")
        .join("etc")
        .join("hosts")
}

fn write_lines(lines: &[String]) -> io::Result<()> {
    let path = hosts_path();
    #[cfg(windows)]
    #[allow(clippy::permissions_set_readonly_false)]
    {
        let mut permissions = fs::metadata(&path)?.permissions();
        permissions.set_readonly(false);
        fs::set_permissions(&path, permissions)?;
    }
    let text = lines.join("\r\n") + "\r\n";
    fs::write(path, text)
}

fn marker_range(lines: &[String], start: &str, end: &str) -> Option<(usize, usize)> {
    let first = lines.iter().position(|line| line == start)?;
    let last = lines.iter().skip(first + 1).position(|line| line == end)? + first + 1;
    Some((first, last))
}

fn strip_managed(lines: &[String]) -> (Vec<String>, Vec<(usize, String)>) {
    let mut cleaned = Vec::new();
    let mut backups = Vec::new();
    let mut skipping = false;
    for (index, raw) in lines.iter().enumerate() {
        let line = raw.trim();
        if line == START || line == BACKUP_START {
            skipping = true;
            continue;
        }
        if line == END || line == BACKUP_END {
            skipping = false;
            continue;
        }
        if skipping {
            continue;
        }
        if line.starts_with('#') || line.is_empty() {
            cleaned.push(raw.clone());
            continue;
        }
        let parts: Vec<&str> = line.split_whitespace().collect();
        if parts.len() >= 2
            && MANAGED.contains(&parts[1].trim_end_matches('.').to_lowercase().as_str())
        {
            backups.push((index, raw.clone()));
            continue;
        }
        cleaned.push(raw.clone());
    }
    (cleaned, backups)
}

pub fn status() -> (bool, Vec<String>) {
    let Ok(text) = fs::read_to_string(hosts_path()) else {
        return (false, Vec::new());
    };
    let lines: Vec<String> = text.lines().map(str::to_string).collect();
    let Some((start, end)) = marker_range(&lines, START, END) else {
        return (false, Vec::new());
    };
    let entries = lines[start + 1..end]
        .iter()
        .filter(|line| !line.trim().is_empty())
        .cloned()
        .collect();
    (true, entries)
}

pub fn apply() -> Result<(), String> {
    if !cfg!(windows) {
        return Err("hosts 模式仅支持 Windows".into());
    }
    if !is_admin() {
        return Err("需要管理员权限才能修改 hosts".into());
    }
    let path = hosts_path();
    let text = fs::read_to_string(&path).map_err(|e| format!("读取 hosts 失败：{e}"))?;
    let lines: Vec<String> = text.lines().map(str::to_string).collect();
    let (mut cleaned, backups) = strip_managed(&lines);

    cleaned.push(String::new());
    cleaned.push(START.into());
    for domain in MANAGED {
        cleaned.push(format!("127.0.0.1 {domain}"));
    }
    cleaned.push(END.into());
    if !backups.is_empty() {
        cleaned.push(String::new());
        cleaned.push(BACKUP_START.into());
        for (index, line) in backups {
            cleaned.push(format!("#{index} {line}"));
        }
        cleaned.push(BACKUP_END.into());
    }
    write_lines(&cleaned).map_err(|e| format!("写入 hosts 失败：{e}"))
}

pub fn restore() {
    if !cfg!(windows) || !is_admin() {
        return;
    }
    let Ok(text) = fs::read_to_string(hosts_path()) else {
        return;
    };
    let lines: Vec<String> = text.lines().map(str::to_string).collect();
    if marker_range(&lines, START, END).is_none() {
        return;
    }

    let (mut cleaned, _) = strip_managed(&lines);
    let mut backups = Vec::new();
    if let Some((start, end)) = marker_range(&lines, BACKUP_START, BACKUP_END) {
        for raw in &lines[start + 1..end] {
            let line = raw.trim();
            let Some(rest) = line.strip_prefix('#') else {
                continue;
            };
            let Some((index, original)) = rest.split_once(' ') else {
                continue;
            };
            if let Ok(index) = index.parse::<usize>() {
                backups.push((index, original.to_string()));
            }
        }
    }
    backups.sort_by_key(|item| item.0);
    for (index, original) in backups {
        if !cleaned.contains(&original) {
            let position = index.min(cleaned.len());
            cleaned.insert(position, original);
        }
    }
    let _ = write_lines(&cleaned);
}
