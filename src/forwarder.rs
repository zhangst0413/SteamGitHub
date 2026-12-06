use crate::dns::Resolver;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Arc;
use std::time::Duration;
use tokio::io::copy_bidirectional;
use tokio::net::{TcpListener, TcpStream};

pub async fn run(resolver: Arc<Resolver>, shutdown: Arc<AtomicBool>) -> Result<(), String> {
    let listener = TcpListener::bind("127.0.0.1:443")
        .await
        .map_err(|e| format!("监听 127.0.0.1:443 失败：{e}"))?;

    while !shutdown.load(Ordering::Relaxed) {
        tokio::select! {
            accepted = listener.accept() => {
                if let Ok((client, _)) = accepted {
                    let resolver = resolver.clone();
                    tokio::spawn(async move { handle(client, resolver).await });
                }
            }
            _ = tokio::time::sleep(Duration::from_millis(300)) => {}
        }
    }
    Ok(())
}

async fn handle(mut client: TcpStream, resolver: Arc<Resolver>) {
    let Some(ip) = resolver.pick().await else {
        return;
    };
    let Ok(mut upstream) = TcpStream::connect((ip, 443)).await else {
        resolver.mark_bad(ip);
        return;
    };
    if let Ok((client_to_upstream, _)) = copy_bidirectional(&mut client, &mut upstream).await {
        if client_to_upstream == 0 {
            resolver.mark_bad(ip);
        }
    }
}
