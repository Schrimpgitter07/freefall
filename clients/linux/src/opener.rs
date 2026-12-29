use freefall_client_core::backend::Opener;
use std::path::Path;
use std::process::{Command, Stdio};

pub struct LinuxOpener;

/// Start a detached browser command with all stdio on /dev/null.
fn spawn_detached(cmd: &mut Command) -> bool {
    cmd.stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .spawn()
        .is_ok()
}

impl Opener for LinuxOpener {
    fn open_url(&self, url: &str) -> Result<(), String> {
        // Firefox first (native binary or Flatpak export), then Chromium,
        // then the desktop's default handler. The URL opens a new tab in the
        // running browser.
        let home = std::env::var("HOME").unwrap_or_default();
        let flatpak = format!("{home}/.local/share/flatpak/exports/bin/org.mozilla.firefox");
        let candidates = [
            "firefox".to_string(),
            "/var/lib/flatpak/exports/bin/org.mozilla.firefox".to_string(),
            flatpak,
        ];
        for browser in &candidates {
            if browser.contains('/') && !Path::new(browser).exists() {
                continue;
            }
            if spawn_detached(Command::new(browser).arg(url)) {
                return Ok(());
            }
        }

        if spawn_detached(Command::new("chromium").arg("--new-tab").arg(url)) {
            return Ok(());
        }

        if spawn_detached(Command::new("xdg-open").arg(url)) {
            Ok(())
        } else {
            Err("failed to launch browser (firefox, chromium and xdg-open failed)".into())
        }
    }
}
