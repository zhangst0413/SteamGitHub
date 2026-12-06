use reqwest::Client;
use serde_json::Value;
use std::collections::HashMap;
use std::env;
use std::fs;
use std::net::{IpAddr, Ipv4Addr, SocketAddr, UdpSocket};
use std::path::PathBuf;
use std::str::FromStr;
use std::sync::{Arc, Mutex, RwLock};
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};
use tokio::task::JoinSet;

const DOH: [&str; 4] = [
    "https://doh.pub/dns-query",
    "https://dns.alidns.com/resolve",
    "https://doh.360.cn/resolve",
    "https://dns.google/resolve",
];
const UDP_DNS: [&str; 3] = ["223.5.5.5", "119.29.29.29", "114.114.114.114"];
const STATIC_IPS: [&str; 12] = [
    "20.205.243.166",
    "140.82.114.3",
    "140.82.114.4",
    "20.27.177.113",
    "20.247.166.64",
    "140.82.112.3",
    "140.82.113.3",
    "140.82.116.3",
    "140.82.121.3",
    "192.30.255.112",
    "192.30.255.113",
    "20.6.7.17",
];
const FRESH_TTL: Duration = Duration::from_secs(30);
const HEALTHY_TTL: Duration = Duration::from_secs(30);
const BAD_TTL: Duration = Duration::from_secs(10);

#[derive(Clone)]
pub struct Resolver {
    client: Client,
    fresh: Arc<RwLock<(Instant, Vec<IpAddr>)>>,
    healthy: Arc<RwLock<(Instant, Vec<IpAddr>)>>,
    bad: Arc<Mutex<HashMap<IpAddr, Instant>>>,
    current: Arc<Mutex<Option<IpAddr>>>,
}

impl Resolver {
    pub fn new() -> Result<Self, String> {
        let client = Client::builder()
            .no_proxy()
            .timeout(Duration::from_secs(4))
            .build()
            .map_err(|e| e.to_string())?;
        Ok(Self {
            client,
            fresh: Arc::new(RwLock::new((Instant::now() - FRESH_TTL, Vec::new()))),
            healthy: Arc::new(RwLock::new((Instant::now() - HEALTHY_TTL, Vec::new()))),
            bad: Arc::new(Mutex::new(HashMap::new())),
            current: Arc::new(Mutex::new(None)),
        })
    }

    pub fn current(&self) -> Option<IpAddr> {
        *self.current.lock().unwrap()
    }

    fn is_local(ip: IpAddr) -> bool {
        match ip {
            IpAddr::V4(ip) => ip.is_loopback() || ip.is_unspecified() || ip.is_link_local(),
            IpAddr::V6(ip) => ip.is_loopback() || ip.is_unspecified(),
        }
    }

    fn cache_path() -> PathBuf {
        let root = env::var_os("LOCALAPPDATA")
            .map(PathBuf::from)
            .unwrap_or_else(|| PathBuf::from("."));
        root.join("steamgithub").join("nodes.json")
    }

    fn load_cache() -> Option<String> {
        fs::read_to_string(Self::cache_path()).ok()
    }

    fn save_cache(ip: IpAddr) {
        let path = Self::cache_path();
        let _ = fs::create_dir_all(path.parent().unwrap_or(std::path::Path::new(".")));
        let mut data: serde_json::Map<String, Value> = fs::read_to_string(&path)
            .ok()
            .and_then(|text| serde_json::from_str(&text).ok())
            .unwrap_or_default();
        data.insert("github.com".into(), Value::String(ip.to_string()));
        let _ = fs::write(path, serde_json::to_string(&data).unwrap_or_default());
    }

    fn cached() -> Option<IpAddr> {
        let text = Self::load_cache()?;
        let data: Value = serde_json::from_str(&text).ok()?;
        data.get("github.com")?.as_str()?.parse().ok()
    }

    async fn resolve_doh(&self) -> Vec<IpAddr> {
        let mut result = Vec::new();
        for base in DOH {
            let url = format!("{base}?name=github.com&type=A");
            let Ok(response) = self.client.get(url).send().await else {
                continue;
            };
            let Ok(value) = response.json::<Value>().await else {
                continue;
            };
            let Some(answers) = value.get("Answer").and_then(Value::as_array) else {
                continue;
            };
            for answer in answers {
                if answer.get("type").and_then(Value::as_i64) != Some(1) {
                    continue;
                }
                let Some(data) = answer.get("data").and_then(Value::as_str) else {
                    continue;
                };
                if let Ok(ip) = Ipv4Addr::from_str(data) {
                    let ip = IpAddr::V4(ip);
                    if !result.contains(&ip) {
                        result.push(ip);
                    }
                }
            }
            if result.len() >= 2 {
                break;
            }
        }
        result
    }

    fn dns_packet(host: &str) -> (u16, Vec<u8>) {
        let seed = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap_or_default();
        let id = (seed.subsec_nanos() ^ seed.as_millis() as u32) as u16;
        let mut packet = Vec::from(id.to_be_bytes());
        packet.extend_from_slice(&[0x01, 0x00, 0x00, 0x01, 0, 0, 0, 0, 0, 0]);
        for part in host.split('.') {
            packet.push(part.len() as u8);
            packet.extend_from_slice(part.as_bytes());
        }
        packet.push(0);
        packet.extend_from_slice(&[0, 1, 0, 1]);
        (id, packet)
    }

    fn skip_name(data: &[u8], mut pos: usize) -> Option<usize> {
        loop {
            let len = *data.get(pos)? as usize;
            if len == 0 {
                return Some(pos + 1);
            }
            if len & 0xC0 != 0 {
                return Some(pos + 2);
            }
            pos += 1 + len;
        }
    }

    fn udp_resolve(host: &str) -> Vec<IpAddr> {
        let (id, packet) = Self::dns_packet(host);
        let socket = match UdpSocket::bind("0.0.0.0:0") {
            Ok(socket) => socket,
            Err(_) => return Vec::new(),
        };
        let _ = socket.set_read_timeout(Some(Duration::from_secs(2)));
        let mut result = Vec::new();
        for server in UDP_DNS {
            if socket.send_to(&packet, format!("{server}:53")).is_err() {
                continue;
            }
            let mut buffer = [0u8; 4096];
            let Ok((size, _)) = socket.recv_from(&mut buffer) else {
                continue;
            };
            if size < 12 || u16::from_be_bytes([buffer[0], buffer[1]]) != id {
                continue;
            }
            let count = u16::from_be_bytes([buffer[6], buffer[7]]) as usize;
            let Some(mut pos) = Self::skip_name(&buffer, 12) else {
                continue;
            };
            pos += 4;
            for _ in 0..count {
                let Some(next) = Self::skip_name(&buffer, pos) else {
                    break;
                };
                if next + 10 > size {
                    break;
                }
                let typ = u16::from_be_bytes([buffer[next], buffer[next + 1]]);
                let len = u16::from_be_bytes([buffer[next + 8], buffer[next + 9]]) as usize;
                pos = next + 10;
                if typ == 1 && len == 4 && pos + 4 <= size {
                    let ip = IpAddr::V4(Ipv4Addr::new(
                        buffer[pos],
                        buffer[pos + 1],
                        buffer[pos + 2],
                        buffer[pos + 3],
                    ));
                    if !result.contains(&ip) {
                        result.push(ip);
                    }
                }
                pos += len;
            }
            if result.len() >= 2 {
                break;
            }
        }
        result
    }

    async fn fresh(&self) -> Vec<IpAddr> {
        {
            let cache = self.fresh.read().unwrap();
            if cache.0.elapsed() < FRESH_TTL {
                return cache.1.clone();
            }
        }
        let mut addrs = self.resolve_doh().await;
        addrs.extend(Self::udp_resolve("github.com"));
        let mut seen = Vec::new();
        for ip in addrs {
            if !Self::is_local(ip) && !seen.contains(&ip) {
                seen.push(ip);
            }
        }
        *self.fresh.write().unwrap() = (Instant::now(), seen.clone());
        seen
    }

    async fn candidates(&self, exclude: Option<IpAddr>) -> Vec<IpAddr> {
        let bad = {
            let mut bad = self.bad.lock().unwrap();
            let now = Instant::now();
            bad.retain(|_, at| now.duration_since(*at) < BAD_TTL);
            bad.keys().copied().collect::<Vec<_>>()
        };
        let mut result = Vec::new();
        let mut add = |ip: IpAddr| {
            if !Self::is_local(ip)
                && Some(ip) != exclude
                && !bad.contains(&ip)
                && !result.contains(&ip)
            {
                result.push(ip);
            }
        };
        for ip in self.fresh().await {
            add(ip);
        }
        if let Some(ip) = Self::cached() {
            add(ip);
        }
        for text in STATIC_IPS {
            if let Ok(ip) = Ipv4Addr::from_str(text) {
                add(IpAddr::V4(ip));
            }
        }
        result
    }

    pub async fn probe(&self, ip: IpAddr) -> bool {
        let address = SocketAddr::new(ip, 443);
        let Ok(client) = Client::builder()
            .no_proxy()
            .timeout(Duration::from_secs(4))
            .resolve("github.com", address)
            .build()
        else {
            return false;
        };
        matches!(client.get("https://github.com/").send().await, Ok(response) if response.status().as_u16() < 600)
    }

    pub fn mark_bad(&self, ip: IpAddr) {
        self.bad.lock().unwrap().insert(ip, Instant::now());
        *self.healthy.write().unwrap() = (Instant::now() - HEALTHY_TTL, Vec::new());
        if self.current() == Some(ip) {
            *self.current.lock().unwrap() = None;
        }
    }

    pub fn invalidate(&self) {
        *self.fresh.write().unwrap() = (Instant::now() - FRESH_TTL, Vec::new());
        *self.healthy.write().unwrap() = (Instant::now() - HEALTHY_TTL, Vec::new());
        *self.current.lock().unwrap() = None;
    }

    pub async fn healthy(&self) -> Vec<IpAddr> {
        {
            let cache = self.healthy.read().unwrap();
            if cache.0.elapsed() < HEALTHY_TTL {
                return cache.1.clone();
            }
        }
        let candidates = self.candidates(None).await;
        let mut tasks = JoinSet::new();
        for ip in candidates {
            let resolver = self.clone();
            tasks.spawn(async move { (ip, resolver.probe(ip).await) });
        }
        let mut healthy = Vec::new();
        while let Some(Ok((ip, ok))) = tasks.join_next().await {
            if ok {
                healthy.push(ip);
                if healthy.len() >= 3 {
                    break;
                }
            }
        }
        tasks.abort_all();
        *self.healthy.write().unwrap() = (Instant::now(), healthy.clone());
        healthy
    }

    pub async fn pick(&self) -> Option<IpAddr> {
        let healthy = self.healthy().await;
        let ip = *healthy.first()?;
        *self.current.lock().unwrap() = Some(ip);
        Self::save_cache(ip);
        Some(ip)
    }

    pub async fn rotate(&self) -> bool {
        let old = self.current();
        self.invalidate();
        let candidates = self.candidates(old).await;
        let mut tasks = JoinSet::new();
        for ip in candidates {
            let resolver = self.clone();
            tasks.spawn(async move { (ip, resolver.probe(ip).await) });
        }
        while let Some(Ok((ip, ok))) = tasks.join_next().await {
            if ok {
                *self.current.lock().unwrap() = Some(ip);
                Self::save_cache(ip);
                let mut healthy = self.healthy.write().unwrap();
                healthy.1 = vec![ip];
                healthy.0 = Instant::now();
                return Some(ip) != old;
            }
        }
        tasks.abort_all();
        false
    }

    pub async fn test(&self) -> Result<(), String> {
        for ip in self.healthy().await {
            if self.probe(ip).await {
                println!("github.com -> {ip}: reachable");
                Self::save_cache(ip);
                return Ok(());
            }
        }
        Err("DNS 解析/健康检查失败：github.com 无可用节点".into())
    }
}
