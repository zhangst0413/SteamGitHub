use crate::{dns::Resolver, forwarder};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Arc;
use std::time::Duration;
use tokio::time::interval;

pub async fn run(resolver: Arc<Resolver>, shutdown: Arc<AtomicBool>) -> Result<(), String> {
    let server = tokio::spawn(forwarder::run(resolver.clone(), shutdown.clone()));

    let mut tick = interval(Duration::from_secs(20));
    tick.tick().await;
    tokio::time::sleep(Duration::from_secs(3)).await;

    while !shutdown.load(Ordering::Relaxed) {
        tick.tick().await;
        let unhealthy = match resolver.current() {
            Some(ip) => !resolver.probe(ip).await,
            None => true,
        };
        if unhealthy {
            resolver.rotate().await;
        }
    }
    server.abort();
    Ok(())
}
