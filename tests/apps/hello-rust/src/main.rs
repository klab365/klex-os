//! Test app in Rust, the same as tests/apps/hello-go in Go.
use std::os::unix::net::UnixDatagram;
use std::{env, error::Error, fs, path::Path, thread};

/// Set HELLO_VERSION while building. "broken" stops before the app is ready.
const VERSION: &str = match option_env!("HELLO_VERSION") {
    Some(version) => version,
    None => "dev",
};

fn main() -> Result<(), Box<dyn Error>> {
    println!("hello from Rust, version {VERSION}");
    if VERSION == "broken" {
        return Err("broken on purpose".into());
    }
    fs::write(Path::new(&env::var("DATA_DIR")?).join("version"), VERSION)?;
    // Tells systemd that the app is ready. Only then the update is successful.
    UnixDatagram::unbound()?.send_to(b"READY=1", env::var("NOTIFY_SOCKET")?)?;
    // systemd stops the app with SIGTERM
    loop {
        thread::park();
    }
}
