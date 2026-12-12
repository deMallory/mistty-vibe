//! Message-entry rendering.

use std::sync::Arc;

use ratatui::style::{Modifier, Style};
use ratatui::text::{Line, Span};

use super::startup;
use super::status::{push_command_error, push_command_status, push_compact_status};
use super::user::{push_user, UserView};
use super::RenderedEntry;
use crate::selection::{fold, Fold};
use crate::server::MessageEntry;
use crate::transcript::TranscriptEntry;
use crate::ui::markdown::{self, LinkedLines};
use crate::ui::theme;

/// The per-frame state a message renders with.
#[derive(Clone, Copy)]
pub(super) struct MessageView {
    pub selected: bool,
    pub expanded: bool,
    /// A prompt's pastes shown in full, bit `i` for its `i`th.
    pub pastes: u64,
    /// `/raw`: an agent message shows its Markdown source.
    pub raw: bool,
}

pub(super) fn render(
    entry: &TranscriptEntry<'_>,
    message: &MessageEntry,
    width: u16,
    view: MessageView,
    pulse_frame: usize,
    cache: Option<&mut markdown::MarkdownCache>,
) -> RenderedEntry {
    let mut lines = LinkedLines::default();
    match message.role.as_str() {
        "user" => push_user(
            &mut lines,
            message,
            width,
            UserView::of(entry, view.selected, (view.expanded, view.pastes)),
        ),
        "assistant" if view.raw => {
            let build = || super::raw::lines(&message_text(message), width);
            let prepared = match cache {
                Some(cache) => cache.prepare_wrapped(
                    entry.index,
                    entry.rev,
                    width,
                    theme::active_index(),
                    build,
                ),
                None => Arc::new(markdown::PreparedMarkdown::from_wrapped(build(), width)),
            };
            return RenderedEntry::prepared(prepared, false);
        }
        "command_result" => push_command_result(&mut lines, &message_text(message), width, false),
        "agent_statistics" => push_command_result(&mut lines, &message_text(message), width, true),
        "command_status" => push_command_status(
            &mut lines,
            &message_text(message),
            width,
            "✓",
            theme::status_ready(),
        ),
        "command_warning" => push_command_status(
            &mut lines,
            &message_text(message),
            width,
            "⚠",
            theme::warning(),
        ),
        "command_error" => push_command_error(&mut lines, &message_text(message), width),
        "warning" => startup::push_warning(&mut lines, &message_text(message), width),
        "subagent_info" => {
            push_subagent_severity(&mut lines, &message_text(message), width, theme::success())
        }
        "subagent_error" => {
            push_subagent_severity(&mut lines, &message_text(message), width, theme::error())
        }
        "whats_new" => startup::push_whats_new(&mut lines, &message_text(message), width),
        "plan_offer" => startup::push_plan_offer(&mut lines, &message_text(message), width),
        "startup_notices" => {
            startup::push_startup_notices(&mut lines, &message_text(message), width)
        }
        "notice_warning" | "notice_error" => startup::push_notice_row(
            &mut lines,
            &message_text(message),
            width,
            message.role == "notice_error",
        ),
        "progress_status" => push_compact_status(
            &mut lines,
            &message_text(message),
            entry.entry.in_progress(),
            false,
            pulse_frame,
        ),
        "step" => push_step(&mut lines, message, entry.entry.in_progress(), pulse_frame),
        _ => {
            let prepared = match cache {
                Some(cache) => {
                    cache.prepare(entry.index, entry.rev, width, theme::active_index(), || {
                        message_text(message)
                    })
                }
                None => Arc::new(markdown::prepare_uncached(&message_text(message), width)),
            };
            return RenderedEntry::prepared(prepared, message.role == "assistant");
        }
    }
    RenderedEntry::owned(lines)
}

/// MTY-1250: a harness-derived step entry. The plan renders as a numbered
/// list, a step as a status row (pulse while running, mark when settled),
/// the recap as a settled block, the progress report as plain lines with no
/// mark. Verdicts carry no hue.
fn push_step(
    lines: &mut LinkedLines,
    message: &MessageEntry,
    in_progress: bool,
    pulse_frame: usize,
) {
    let text = message_text(message);
    match message.step_kind.as_deref() {
        Some("plan") => {
            lines.push_gap();
            for line in text.lines() {
                lines.push(Line::from(Span::styled(
                    line.to_string(),
                    theme::text(theme::foreground()),
                )));
            }
        }
        Some("recap") => {
            lines.push_gap();
            let all_done = complete_count(text.lines().next().unwrap_or_default());
            for (index, line) in text.lines().enumerate() {
                let marker = if index == 0 && all_done {
                    Span::styled("✓ ", theme::text(theme::status_ready()))
                } else {
                    Span::raw("  ")
                };
                lines.push(Line::from(vec![
                    marker,
                    Span::styled(line.to_string(), theme::text(theme::foreground())),
                ]));
            }
        }
        Some("progress") => {
            lines.push_gap();
            for line in text.lines() {
                lines.push(Line::from(Span::styled(
                    line.to_string(),
                    theme::text(theme::foreground()),
                )));
            }
        }
        _ => push_compact_status(lines, &text, in_progress, false, pulse_frame),
    }
}

/// Whether a recap's count line reads "N of N items done" with both numbers
/// equal: every plan item settled, so the row earns the mark.
fn complete_count(line: &str) -> bool {
    let Some(counts) = line.strip_suffix(" items done") else {
        return false;
    };
    let Some((done, total)) = counts.split_once(" of ") else {
        return false;
    };
    let (Ok(done), Ok(total)) = (done.parse::<usize>(), total.parse::<usize>()) else {
        return false;
    };
    done == total
}

pub(super) fn message_text(message: &MessageEntry) -> String {
    message.text("\n")
}

/// A content command's markdown, indented like an assistant reply with tight heading margins.
pub(super) fn push_command_result(
    lines: &mut LinkedLines,
    text: &str,
    width: u16,
    muted_emphasis: bool,
) {
    let mut body = markdown::command_result_linked(text, width);
    if muted_emphasis {
        body.restyle(mute_emphasis);
    }
    lines.append(body);
}

/// Statistics text: emphasis is secondary text, muted instead of italic.
fn mute_emphasis(span: &mut Span<'static>) {
    if span.style.add_modifier.contains(Modifier::ITALIC) {
        span.style = span
            .style
            .remove_modifier(Modifier::ITALIC)
            .patch(theme::muted_style());
    }
}

/// A user message with a severity: a heavy left border in the severity color,
/// the content colored the same, one blank row above, no prompt char and no
/// separator.
fn push_subagent_severity(
    lines: &mut LinkedLines,
    text: &str,
    width: u16,
    color: ratatui::style::Color,
) {
    lines.push_gap();
    let style = theme::text(color);
    let border = Style::default().fg(color);
    let body_width = (width.saturating_sub(3)) as usize;
    for (row, gap) in fold::wrap_hard(text, body_width) {
        let line = Line::from(vec![
            Span::styled("┃ ", border),
            Span::styled(row, style),
            Span::raw(" "),
        ]);
        lines.push_folded(line, Fold::hung(gap, 2));
    }
}

#[cfg(test)]
mod tests;
