use ratatui::style::{Modifier, Style};

use super::{push_command_result, push_step};
use crate::server::{MessageContent, MessageEntry};
use crate::ui::markdown::LinkedLines;
use crate::ui::theme;

const TEXT: &str = "- **Tokens**: 1.23M _(1,234,567)_";

fn exact_style(muted_emphasis: bool) -> Style {
    let mut lines = LinkedLines::default();
    push_command_result(&mut lines, TEXT, 80, muted_emphasis);
    lines
        .lines()
        .iter()
        .flat_map(|line| &line.spans)
        .find(|span| span.content.contains("(1,234,567)"))
        .map(|span| span.style)
        .expect("the exact count renders")
}

#[test]
fn agent_statistics_render_emphasis_muted_instead_of_italic() {
    let style = exact_style(true);
    assert!(!style.add_modifier.contains(Modifier::ITALIC));
    assert_eq!(style.fg, Some(theme::muted()));
    assert_eq!(style.add_modifier.contains(Modifier::DIM), theme::is_ansi());
}

#[test]
fn command_results_keep_their_italics() {
    let style = exact_style(false);
    assert!(style.add_modifier.contains(Modifier::ITALIC));
    assert_ne!(style.fg, Some(theme::muted()));
}

fn recap_message(recap: &str) -> MessageEntry {
    MessageEntry {
        generation_status: Some("completed".to_string()),
        role: "step".to_string(),
        source: Some("harness".to_string()),
        step_kind: Some("recap".to_string()),
        content: vec![MessageContent::Text {
            text: recap.to_string(),
        }],
        user_display_content: None,
    }
}

fn recap_first_marker(recap: &str) -> String {
    let mut lines = LinkedLines::default();
    push_step(&mut lines, &recap_message(recap), false, 0);
    lines
        .lines()
        .iter()
        .find(|line| {
            line.spans
                .iter()
                .any(|span| span.content.contains("items done"))
        })
        .expect("the recap count line renders")
        .spans[0]
        .content
        .to_string()
}

#[test]
fn recap_gets_the_mark_only_when_every_item_is_done() {
    assert_eq!(
        recap_first_marker("3 of 3 items done\nWhat changed:\n- A"),
        "✓ "
    );
    assert_eq!(
        recap_first_marker("1 of 3 items done\nWhat changed:\n- A"),
        "  "
    );
    assert_eq!(
        recap_first_marker("0 of 3 items done\nWhat is next:\n- A"),
        "  "
    );
}

fn progress_message(text: &str) -> MessageEntry {
    MessageEntry {
        generation_status: Some("completed".to_string()),
        role: "step".to_string(),
        source: Some("harness".to_string()),
        step_kind: Some("progress".to_string()),
        content: vec![MessageContent::Text {
            text: text.to_string(),
        }],
        user_display_content: None,
    }
}

#[test]
fn progress_rows_render_as_plain_lines_without_a_mark() {
    let mut lines = LinkedLines::default();
    push_step(
        &mut lines,
        &progress_message("Turn running: 3 tool calls, 2 min"),
        false,
        0,
    );
    let rendered: String = lines
        .lines()
        .iter()
        .find(|line| {
            line.spans
                .iter()
                .any(|span| span.content.contains("Turn running"))
        })
        .expect("the progress line renders")
        .spans
        .iter()
        .map(|span| span.content.to_string())
        .collect();
    assert_eq!(rendered, "Turn running: 3 tool calls, 2 min");
    assert!(!rendered.contains('✓'));
}
