//! The agent's voice-out audio (kind 3, PCM16 24 kHz mono), decoded for
//! terminal output.
//!
//! The brain's `emit_media(3, ...)` frames carry native-audio replies.
//! This headless client cannot play sound, so [`voice_to_said`] turns each
//! frame into a short `say:` line naming how much audio arrived and how
//! loud it was. The transcript the brain also emits (`live.transcript`,
//! agent) already carries the words; this line only proves on the
//! terminal that voice audio arrived, and which chunk it was.

use crate::media;

/// One `say:` line per voice-out frame, or none when the frame is not a
/// kind-3 media frame. The payload's peak level is the largest absolute
/// PCM16 sample (0 for silence or an empty frame).
pub fn voice_to_said(frame: &[u8]) -> Option<Vec<String>> {
    let (kind, _ts, seq, payload) = media::decode(frame).ok()?;
    if kind != media::MediaKind::VoiceOut {
        return None;
    }
    let seconds = payload.len() as f64 / 2.0 / 24000.0;
    let peak = payload
        .chunks_exact(2)
        .map(|s| i16::from_le_bytes([s[0], s[1]]).unsigned_abs() as u32)
        .max()
        .unwrap_or(0);
    Some(vec![format!(
        "voice chunk {seq}: {:.2} s of audio, peak {peak}",
        seconds
    )])
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::media::{MediaKind, encode};

    fn pcm(samples: &[i16]) -> Vec<u8> {
        samples.iter().flat_map(|s| s.to_le_bytes()).collect()
    }

    #[test]
    fn a_voice_frame_becomes_a_say_line_with_peak_and_duration() {
        let f = encode(MediaKind::VoiceOut, 2.0, 9, &pcm(&[0, 100, -2000, 300]));
        let said = voice_to_said(&f).expect("a voice frame says something");
        assert_eq!(said.len(), 1);
        assert!(said[0].starts_with("voice chunk 9:"), "{}", said[0]);
        assert!(said[0].contains("peak 2000"), "{}", said[0]);
        // 4 samples at 24 kHz = 0.17 ms -> rounds to 0.00 s.
        assert!(said[0].contains("0.00 s"), "{}", said[0]);
    }

    #[test]
    fn a_longer_frame_reports_seconds() {
        // One second of silence.
        let f = encode(MediaKind::VoiceOut, 0.0, 1, &vec![0u8; 24000 * 2]);
        let said = voice_to_said(&f).unwrap();
        assert!(said[0].contains("1.00 s"), "{}", said[0]);
        assert!(said[0].contains("peak 0"), "{}", said[0]);
    }

    #[test]
    fn non_voice_frames_and_short_bytes_say_nothing() {
        for kind in [MediaKind::ScreenFrame, MediaKind::AudioIn] {
            let f = encode(kind, 0.0, 1, &pcm(&[1, 2]));
            assert_eq!(voice_to_said(&f), None, "{kind:?}");
        }
        assert_eq!(voice_to_said(&[2, 0, 1]), None, "shorter than a header");
        assert_eq!(voice_to_said(&[]), None);
    }

    #[test]
    fn an_odd_trailing_byte_is_ignored_not_panicked() {
        let mut payload = pcm(&[7, -7]);
        payload.push(0xff);
        let f = encode(MediaKind::VoiceOut, 0.0, 3, &payload);
        let said = voice_to_said(&f).expect("odd byte tolerated");
        assert!(said[0].contains("peak 7"), "{}", said[0]);
    }
}
