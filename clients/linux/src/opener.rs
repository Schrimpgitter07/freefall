use freefall_client_core::backend::Opener;
use std::process::Command;

pub struct LinuxOpener;

impl Opener for LinuxOpener {
    fn open_url(&self, url: &str) -> Result<(), String> {
        // Try chromium first, then xdg-open.
        // We use spawn and detach.
        let status = Command::new("chromium")
            .arg("--new-tab")
            .arg(url)
            .stdin(std::process::Stdio::null())
            .stdout(std::process::Stdio::null())
            .stderr(std::process::Stdio::null())
            .spawn();

        if status.is_ok() {
            return Ok(());
        }

        let xdg = Command::new("xdg-open")
            .arg(url)
            .stdin(std::process::Stdio::null())
            .stdout(std::process::Stdio::null())
            .stderr(std::process::Stdio::null())
            .spawn();

        if xdg.is_ok() {
            Ok(())
        } else {
            Err("failed to launch browser (chromium and xdg-open failed)".into())
        }
    }
}
