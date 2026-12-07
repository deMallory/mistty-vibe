//! One worker's last lines as plain text, for the host's screen.

use std::collections::VecDeque;

use serde_json::Value;

use crate::server::{is_discarded_draft, HistoryEntry, NoticeEntry};

/// Lines kept per worker; older ones drop off the top.
pub const TAIL_LINES: usize = 200;

/// What a worker's channel reports, once its turns' entries settle.
pub enum WorkerEvent {
    Started(Value),
    Completed(Value),
    Entry(Value),
    Ended,
}

#[derive(Default)]
pub struct Tail {
    lines: VecDeque<String>,
    pub busy: bool,
}

impl Tail {
    pub fn apply(&mut self, event: WorkerEvent) {
        match event {
            WorkerEvent::Started(_) => self.busy = true,
            WorkerEvent::Completed(_) => {
                self.busy = false;
                self.push(String::new());
            }
            WorkerEvent::Ended => {
                self.busy = false;
                self.push("(the worker ended)".into());
            }
            WorkerEvent::Entry(entry) => {
                for line in entry_lines(&entry) {
                    self.push(line);
                }
            }
        }
    }

    pub fn lines(&self) -> impl Iterator<Item = &str> {
        self.lines.iter().map(String::as_str)
    }

    fn push(&mut self, line: String) {
        if self.lines.len() == TAIL_LINES {
            self.lines.pop_front();
        }
        self.lines.push_back(line);
    }
}

/// The plain text of a settled entry: messages, tool calls and notices; nothing for the rest.
pub fn entry_lines(entry: &Value) -> Vec<String> {
    let text = match HistoryEntry::from_value(entry) {
        HistoryEntry::Message(_) if is_discarded_draft(entry) => return Vec::new(),
        HistoryEntry::Message(message) if message.role == "user" => {
            format!("> {}", message.text("\n"))
        }
        HistoryEntry::Message(message) => message.text("\n\n"),
        HistoryEntry::Effect(effect) => {
            let (verb, message, suffix) = effect.summary();
            let mark = if effect.success() { "•" } else { "✗" };
            format!("{mark} {verb} {message}{suffix}")
        }
        HistoryEntry::Notice(notice) if !hook_progress(&notice) => format!("! {}", notice.message),
        _ => return Vec::new(),
    };
    if text.trim().is_empty() {
        return Vec::new();
    }
    text.lines().map(str::to_owned).collect()
}

/// Hook start, end and output notices, which fill a worker's tail on every turn; a failed hook stays.
fn hook_progress(notice: &NoticeEntry) -> bool {
    notice.detail.as_ref().is_some_and(|detail| {
        detail
            .kind
            .as_deref()
            .is_some_and(|kind| kind.starts_with("hook_"))
            && detail.status.as_deref() != Some("error")
    })
}
