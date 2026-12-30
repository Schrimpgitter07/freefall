use freefall_client_core::backend::Opener;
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
        // Chromium/Chrome zuerst – als NEUES Fenster (Freefall soll nicht im
        // laufenden Browserfenster des Nutzers arbeiten), dann xdg-open.
        for browser in ["chromium", "chromium-browser", "google-chrome", "google-chrome-stable"] {
            if spawn_detached(Command::new(browser).arg("--new-window").arg(url)) {
                return Ok(());
            }
        }

        if spawn_detached(Command::new("xdg-open").arg(url)) {
            Ok(())
        } else {
            Err("failed to launch browser (chromium, chrome and xdg-open failed)".into())
        }
    }
}
