use std::{env, fs, io::{self, BufRead, BufReader, Write}, path::PathBuf, process::{Child, Command, Stdio}, sync::mpsc, thread, time::{Duration, Instant}};

fn root() -> io::Result<PathBuf> {
    if let Some(p) = env::var_os("CLIPPER_ROOT") {
        let p = PathBuf::from(p);
        if p.join("AppPayload/desktop_backend.py").is_file() { return Ok(p); }
        return Err(io::Error::new(io::ErrorKind::NotFound, "CLIPPER_ROOT has no AppPayload"));
    }
    for start in [env::current_exe()?.parent().unwrap().to_path_buf(), env::current_dir()?] {
        for p in start.ancestors() {
            if p.join("AppPayload/desktop_backend.py").is_file() { return Ok(p.to_path_buf()); }
        }
    }
    Err(io::Error::new(io::ErrorKind::NotFound, "AppPayload not found; set CLIPPER_ROOT"))
}

fn loopback(s: &str) -> bool {
    s.strip_prefix("http://127.0.0.1:").and_then(|p| p.parse::<u16>().ok()).is_some_and(|p| p > 0)
}

struct Engine(Child);
impl Drop for Engine {
    fn drop(&mut self) {
        drop(self.0.stdin.take()); // existing backend's lifetime pipe
        let until = Instant::now() + Duration::from_secs(8);
        while Instant::now() < until {
            if matches!(self.0.try_wait(), Ok(Some(_))) { return; }
            thread::sleep(Duration::from_millis(100));
        }
        let _ = self.0.kill();
        let _ = self.0.wait();
    }
}

fn run() -> Result<(), Box<dyn std::error::Error>> {
    let root = root()?.canonicalize()?;
    let payload = root.join("AppPayload");
    let runtime = root.join("runtime");
    let data = env::var_os("CLIPPER_DATA_DIR").map(PathBuf::from)
        .unwrap_or_else(|| payload.join("user_data").join("native-migration"));
    fs::create_dir_all(&data)?;
    let data = data.canonicalize()?;
    let log = fs::File::create(data.join("native-backend.log"))?;
    let stderr = log.try_clone()?;
    let python = env::var_os("CLIPPER_PYTHON").map(PathBuf::from)
        .unwrap_or_else(|| runtime.join(if cfg!(windows) { "python.exe" } else { "python" }));
    let python = if !python.is_file() && env::var_os("CLIPPER_PYTHON").is_none() {
        PathBuf::from(if cfg!(windows) { "python.exe" } else { "python3" })
    } else { python };
    let exe = env::current_exe()?;
    let host = env::var_os("CLIPPER_QT_HOST").map(PathBuf::from)
        .unwrap_or_else(|| exe.parent().unwrap().join(if cfg!(windows) { "ClipperStudio.exe" } else { "ClipperStudio" }));
    if !host.is_file() { return Err(format!("Qt host not found: {}", host.display()).into()); }
    let path = env::join_paths([runtime.clone(),runtime.join("ffmpeg"),runtime.join("site-packages/numpy.libs"),runtime.join("site-packages/av.libs")].into_iter()
        .chain(env::split_paths(&env::var_os("PATH").unwrap_or_default())))?;
    let mut command = Command::new(python);
    command.args(["-X", "utf8", "-u"]).arg(payload.join("desktop_backend.py")).arg(&data)
        .current_dir(&payload).env("PATH", path).env("CLIPPER_DESKTOP", "1")
        .env("PLAYWRIGHT_BROWSERS_PATH", if runtime.join("ms-playwright").is_dir() {runtime.join("ms-playwright")} else {data.join("ms-playwright")})
        .stdin(Stdio::piped()).stdout(Stdio::piped()).stderr(Stdio::from(stderr));
    let cert = runtime.join("site-packages/certifi/cacert.pem");
    if cert.is_file() { command.env("SSL_CERT_FILE", cert); }
    #[cfg(windows)] {
        use std::os::windows::process::CommandExt;
        command.creation_flags(0x08000000);
    }
    let mut engine = Engine(command.spawn()?);
    let stdout = engine.0.stdout.take().ok_or("missing backend stdout")?;
    let (tx, rx) = mpsc::sync_channel(1);
    thread::spawn(move || {
        let mut log = log;
        for line in BufReader::new(stdout).lines().map_while(Result::ok) {
            if let Some(addr) = line.strip_prefix("CLIPPER_READY ") {
                if loopback(addr) { let _ = tx.try_send(addr.to_owned()); }
            }
            let _ = writeln!(log, "{line}");
        }
    });
    let address = rx.recv_timeout(Duration::from_secs(20))
        .map_err(|e| format!("Backend not ready: {e}; {}", data.join("native-backend.log").display()))?;
    let mut ui_command=Command::new(host);
    ui_command.arg("--backend").arg(address).env("CLIPPER_NATIVE_DATA_DIR",&data).env("CLIPPER_QT_LOG",env::var_os("CLIPPER_QT_LOG").unwrap_or_else(||data.join("native-ui.log").into_os_string()));
    if env::args().any(|a| a=="--package-smoke") {ui_command.arg("--connected-smoke");}
    let mut ui=ui_command.spawn()?;
    loop {
        if let Some(status) = ui.try_wait()? {
            if !status.success() { return Err(format!("Qt host exited: {status}").into()); }
            break;
        }
        if engine.0.try_wait()?.is_some() {
            let _ = ui.kill(); let _ = ui.wait();
            return Err("Backend stopped unexpectedly".into());
        }
        thread::sleep(Duration::from_millis(150));
    }
    Ok(())
}
fn main() {
    if let Err(e) = run() { eprintln!("Clipper migration: {e}"); std::process::exit(1); }
}
#[cfg(test)]
mod tests {
    use super::loopback;
    #[test] fn only_loopback() {
        assert!(loopback("http://127.0.0.1:12345"));
        assert!(!loopback("http://127.0.0.1:0"));
        assert!(!loopback("https://127.0.0.1:12345"));
        assert!(!loopback("http://example.org:12345"));
        assert!(!loopback("http://127.0.0.1:12345/path"));
    }
}
