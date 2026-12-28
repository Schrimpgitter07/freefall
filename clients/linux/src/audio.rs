//! Live-mode audio for the Linux headless client: capture from `pw-record`
//! and playback through `pw-play`. Both use raw PCM16 24 kHz mono on stdin/stdout.
//!
//! When the PipeWire CLI tools are not installed, `check_binaries` returns an
//! error message the runner prints before the session starts.

use std::io::Read;
use std::process::{Child, ChildStdin, Command, Stdio};

use freefall_client_core::backend::{AudioSink, AudioSource};

/// Whether `pw-record` and `pw-play` are on `PATH`.
pub fn check_binaries() -> Result<(), String> {
    let which = |name: &str| -> bool {
        std::env::var_os("PATH")
            .as_ref()
            .and_then(|p| std::env::split_paths(p).find(|d| d.join(name).exists()))
            .is_some()
    };
    if !which("pw-record") {
        return Err("pw-record not found (install pipewire-utils or wireplumber)".into());
    }
    if !which("pw-play") {
        return Err("pw-play not found (install pipewire-utils or wireplumber)".into());
    }
    Ok(())
}

/// Audio source: pipes raw PCM16 from `pw-record --format=s16 --rate=24000 --channels=1 -`.
pub struct PwRecordSource {
    child: Option<Child>,
}

impl PwRecordSource {
    pub fn new() -> Result<Self, String> {
        check_binaries()?;
        Ok(PwRecordSource { child: None })
    }
}

impl AudioSource for PwRecordSource {
    fn start(&mut self) -> Result<(), String> {
        let child = Command::new("pw-record")
            .args(["--format=s16", "--rate=24000", "--channels=1", "-"])
            .stdout(Stdio::piped())
            .stderr(Stdio::null())
            .spawn()
            .map_err(|e| format!("pw-record: {e}"))?;
        self.child = Some(child);
        Ok(())
    }

    fn read(&mut self) -> Result<Vec<u8>, String> {
        let child = self.child.as_mut().ok_or("audio source not started")?;
        let stdout = child.stdout.as_mut().ok_or("audio source: no stdout")?;
        // 20 ms at 24 kHz 16-bit mono = 960 bytes. Read whatever is available.
        let mut buf = vec![0u8; 960];
        match stdout.read(&mut buf) {
            Ok(0) => {
                // Process ended (user stopped recording, or pw-record failed).
                Ok(Vec::new())
            }
            Ok(n) => {
                buf.truncate(n);
                Ok(buf)
            }
            Err(e) => Err(format!("pw-record read: {e}")),
        }
    }

    fn stop(&mut self) -> Result<(), String> {
        if let Some(mut child) = self.child.take() {
            child.kill().ok();
            child.wait().ok();
        }
        Ok(())
    }
}

impl Drop for PwRecordSource {
    fn drop(&mut self) {
        let _ = self.stop();
    }
}

/// Audio sink: pipes raw PCM16 into `pw-play --format=s16 --rate=24000 --channels=1 -`.
pub struct PwPlaySink {
    child: Option<Child>,
    stdin: Option<ChildStdin>,
}

impl PwPlaySink {
    pub fn new() -> Result<Self, String> {
        check_binaries()?;
        Ok(PwPlaySink {
            child: None,
            stdin: None,
        })
    }
}

impl AudioSink for PwPlaySink {
    fn start(&mut self, _rate: u32, _channels: u16) -> Result<(), String> {
        let mut child = Command::new("pw-play")
            .args(["--format=s16", "--rate=24000", "--channels=1", "-"])
            .stdin(Stdio::piped())
            .stderr(Stdio::null())
            .stdout(Stdio::null())
            .spawn()
            .map_err(|e| format!("pw-play: {e}"))?;
        let stdin = child.stdin.take().ok_or("pw-play: no stdin")?;
        self.stdin = Some(stdin);
        self.child = Some(child);
        Ok(())
    }

    fn write(&mut self, data: &[u8]) -> Result<(), String> {
        use std::io::Write;
        let stdin = self.stdin.as_mut().ok_or("audio sink not started")?;
        stdin.write_all(data).map_err(|e| format!("pw-play write: {e}"))
    }

    fn stop(&mut self) -> Result<(), String> {
        if let Some(mut child) = self.child.take() {
            drop(self.stdin.take());
            child.kill().ok();
            child.wait().ok();
        }
        Ok(())
    }
}

impl Drop for PwPlaySink {
    fn drop(&mut self) {
        let _ = self.stop();
    }
}
