//! The `vibe workers` screen: each worker's tail, the keys that pick one, and its frame.

use crossterm::event::{KeyCode, KeyEvent, KeyEventKind, KeyModifiers};
use ratatui::backend::TestBackend;
use ratatui::buffer::Buffer;
use ratatui::Terminal;
use serde_json::{json, Value};
use vibe_rs::workers::tail::{entry_lines, Tail, WorkerEvent, TAIL_LINES};
use vibe_rs::workers::view::{pick, render, Key, Worker};

use crate::support::{ctrl, key};

fn message(role: &str, text: &str) -> Value {
    json!({"type": "message", "role": role, "content": [{"type": "text", "text": text}]})
}

fn effect(success: bool) -> Value {
    json!({
        "type": "effect",
        "detail": {"kind": "shell", "display": {"verb": "Running", "message": "cargo test"}},
        "state": {
            "status": "completed",
            "display": {"verb": "Ran", "message": "cargo test", "success": success},
        },
    })
}

fn lines(tail: &Tail) -> Vec<&str> {
    tail.lines().collect()
}

fn released(code: KeyCode) -> KeyEvent {
    KeyEvent::new_with_kind(code, KeyModifiers::NONE, KeyEventKind::Release)
}

fn row(buffer: &Buffer, y: u16) -> String {
    (0..buffer.area.width)
        .map(|x| buffer[(x, y)].symbol())
        .collect::<String>()
        .trim_end()
        .to_owned()
}

fn worker(title: &str, session_id: &str) -> Worker {
    Worker {
        title: title.into(),
        session_id: session_id.into(),
    }
}

#[test]
fn the_tail_keeps_only_the_newest_lines() {
    let mut tail = Tail::default();
    for index in 0..TAIL_LINES + 5 {
        tail.apply(WorkerEvent::Entry(message(
            "assistant",
            &format!("line {index}"),
        )));
    }

    let kept = lines(&tail);
    assert_eq!(kept.len(), TAIL_LINES);
    assert_eq!(kept[0], "line 5");
    assert_eq!(kept[TAIL_LINES - 1], format!("line {}", TAIL_LINES + 4));
}

#[test]
fn an_assistant_message_gives_its_text_lines() {
    assert_eq!(
        entry_lines(&message("assistant", "first\nsecond")),
        ["first", "second"]
    );
}

#[test]
fn a_user_message_is_quoted() {
    assert_eq!(entry_lines(&message("user", "do it")), ["> do it"]);
}

#[test]
fn a_draft_a_hook_discarded_gives_nothing() {
    let mut draft = message("assistant", "never sent");
    draft["outcome"] = json!({"type": "discarded", "cause": "hook"});

    assert!(entry_lines(&draft).is_empty());
}

#[test]
fn an_effect_gives_one_marked_line() {
    assert_eq!(entry_lines(&effect(true)), ["• Ran cargo test"]);
    assert_eq!(entry_lines(&effect(false)), ["✗ Ran cargo test"]);
}

#[test]
fn a_notice_gives_its_message() {
    let notice = json!({"type": "notice", "level": "warning", "message": "rate limited"});

    assert_eq!(entry_lines(&notice), ["! rate limited"]);
}

fn hook_notice(kind: &str, status: Option<&str>, message: &str) -> Value {
    json!({"type": "notice", "level": "info", "message": message,
        "detail": {"kind": kind, "scope": "turn", "status": status}})
}

#[test]
fn hook_progress_gives_nothing() {
    for notice in [
        hook_notice("hook_run_started", None, "Running hooks"),
        hook_notice("hook_started", None, "Running hook ctx"),
        hook_notice(
            "hook_completed",
            Some("ok"),
            "Added context for the model: x",
        ),
        hook_notice("hook_completed", Some("warning"), "Hook ctx completed"),
        hook_notice("hook_run_completed", None, "Hooks completed"),
    ] {
        assert!(entry_lines(&notice).is_empty(), "{notice}");
    }
}

#[test]
fn a_failed_hook_keeps_its_line() {
    let notice = hook_notice(
        "hook_completed",
        Some("error"),
        "Hook gate blocked the edit",
    );

    assert_eq!(entry_lines(&notice), ["! Hook gate blocked the edit"]);
}

#[test]
fn reasoning_gives_nothing() {
    let reasoning = json!({"type": "reasoning", "text": "thinking it over"});

    assert!(entry_lines(&reasoning).is_empty());
}

#[test]
fn a_turn_marks_the_worker_busy_until_it_completes() {
    let mut tail = Tail::default();

    tail.apply(WorkerEvent::Started(json!({})));
    assert!(tail.busy);

    tail.apply(WorkerEvent::Completed(json!({})));
    assert!(!tail.busy);
    assert_eq!(lines(&tail), [""]);
}

#[test]
fn an_ended_worker_is_idle_and_says_so() {
    let mut tail = Tail::default();
    tail.apply(WorkerEvent::Started(json!({})));

    tail.apply(WorkerEvent::Ended);

    assert!(!tail.busy);
    assert_eq!(lines(&tail), ["(the worker ended)"]);
}

#[test]
fn a_digit_picks_a_worker_within_the_count() {
    assert_eq!(pick(key(KeyCode::Char('1')), 2, 3), Some(Key::Select(0)));
    assert_eq!(pick(key(KeyCode::Char('3')), 0, 3), Some(Key::Select(2)));
    assert_eq!(pick(key(KeyCode::Char('4')), 0, 3), None);
}

#[test]
fn tab_and_the_arrows_cycle_and_wrap() {
    assert_eq!(pick(key(KeyCode::Tab), 2, 3), Some(Key::Select(0)));
    assert_eq!(pick(key(KeyCode::Right), 0, 3), Some(Key::Select(1)));
    assert_eq!(pick(key(KeyCode::BackTab), 0, 3), Some(Key::Select(2)));
    assert_eq!(pick(key(KeyCode::Left), 1, 3), Some(Key::Select(0)));
}

#[test]
fn ctrl_c_stops_and_a_release_does_nothing() {
    assert_eq!(pick(ctrl('c'), 0, 3), Some(Key::Stop));
    assert_eq!(pick(released(KeyCode::Char('1')), 0, 3), None);
    assert_eq!(pick(released(KeyCode::Tab), 0, 3), None);
}

#[test]
fn the_screen_shows_the_end_of_the_selected_tail() {
    let workers = [worker("alpha", "session-a"), worker("beta", "session-b")];
    let mut tails = [Tail::default(), Tail::default()];
    for index in 0..20 {
        tails[1].apply(WorkerEvent::Entry(message(
            "assistant",
            &format!("line {index}"),
        )));
    }
    let mut terminal = Terminal::new(TestBackend::new(80, 8)).expect("test terminal");

    terminal
        .draw(|frame| render(frame, &workers, &tails, 1))
        .expect("draw");

    let buffer = terminal.backend().buffer();
    let header = row(buffer, 0);
    assert!(header.contains("alpha"), "{header}");
    assert!(header.contains("beta"), "{header}");
    assert_eq!(row(buffer, 6), "line 19");
    assert!(
        row(buffer, 7).starts_with("session-b"),
        "{}",
        row(buffer, 7)
    );
}
