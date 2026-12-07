//! Live progress of the streaming reasoning entry: the tail's last line, shown
//! in the loading line while reasoning rows are hidden (MTY-1252).

use std::time::Instant;

use serde_json::Value;

use crate::app::{App, Status};
use crate::utils::text::single_line;

/// Bytes of the reasoning tail searched for its latest line, so a delta on a
/// 500 KB trace costs the same as one on a short trace.
const TAIL_WINDOW: usize = 1024;

/// The reasoning entry streaming right now. Bounded: one per session, and
/// `latest` holds at most `TAIL_WINDOW` bytes plus the cut mark.
#[derive(Debug, Clone)]
pub struct ThinkingProgress {
    pub entry_id: String,
    /// First time this client saw the entry, so the line's clock needs no rescan.
    pub started: Instant,
    /// Size of the reasoning text so far, read from the stored string's length.
    pub bytes: usize,
    pub latest: String,
}

/// Refresh after an entry was added or patched, or after a snapshot (`None`).
pub fn sync(app: &mut App, touched: Option<&str>) {
    let fresh = touched.and_then(|id| {
        let text = live_text(app.view.transcript.entry_raw(id)?)?;
        Some((id.to_owned(), text.len(), latest_line(text)))
    });
    if let Some((id, bytes, latest)) = fresh {
        if let Some(progress) = app
            .view
            .thinking_tail
            .as_mut()
            .filter(|progress| progress.entry_id == id)
        {
            progress.bytes = bytes;
            progress.latest = latest;
            return;
        }
        app.view.thinking_tail = Some(ThinkingProgress {
            entry_id: id,
            started: Instant::now(),
            bytes,
            latest,
        });
        return;
    }
    // Any other entry may have settled or pruned the tracked one.
    let still_live = app.view.thinking_tail.as_ref().is_some_and(|progress| {
        app.view
            .transcript
            .entry_raw(&progress.entry_id)
            .and_then(live_text)
            .is_some()
    });
    if !still_live {
        app.view.thinking_tail = None;
    }
}

pub fn clear(app: &mut App) {
    app.view.thinking_tail = None;
}

/// The tail the loading line carries: only while a turn runs with reasoning
/// rows hidden and some text arrived.
pub fn tail(app: &App) -> Option<&ThinkingProgress> {
    if !matches!(app.session.status, Status::Generating { .. })
        || app.view.transcript.show_reasoning()
    {
        return None;
    }
    app.view
        .thinking_tail
        .as_ref()
        .filter(|progress| progress.bytes > 0)
}

/// The text of a reasoning entry still streaming, else `None`.
fn live_text(raw: &Value) -> Option<&str> {
    if raw.get("type").and_then(Value::as_str) != Some("reasoning")
        || raw.get("generationStatus").and_then(Value::as_str) != Some("in_progress")
    {
        return None;
    }
    Some(raw.get("text").and_then(Value::as_str).unwrap_or(""))
}

/// The last non-blank line of `text`, searched only in its tail window. A
/// line that starts before the window gets a leading `…`.
pub fn latest_line(text: &str) -> String {
    let mut start = text.len().saturating_sub(TAIL_WINDOW);
    while !text.is_char_boundary(start) {
        start += 1;
    }
    let tail = text[start..].trim_end();
    let (line, cut) = match tail.rfind('\n') {
        Some(newline) => (&tail[newline + 1..], false),
        None => (tail, start > 0),
    };
    let line = single_line(line);
    if cut && !line.is_empty() {
        format!("…{line}")
    } else {
        line
    }
}
