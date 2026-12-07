//! The `/tools` hub: the app server's modules and the local pantry in a modal
//! over the base view (MTY-1253).

use std::sync::Arc;

use crossterm::event::{KeyCode, KeyEvent, KeyModifiers};
use ratatui::backend::TestBackend;
use ratatui::Terminal;
use serde_json::json;
use vibe_rs::app::{App, Status};
use vibe_rs::commands;
use vibe_rs::focus::Focus;
use vibe_rs::server::Client;
use vibe_rs::tools_hub::{self, Module, ModuleKind};
use vibe_rs::ui;

fn module(body: &str) -> Module {
    Module {
        title: "Memory".to_owned(),
        summary: "Sessions 3, current rules 47".to_owned(),
        body: body.to_owned(),
        kind: ModuleKind::Text,
    }
}

/// A hub open on a session, with no command channel: `read` stays local.
fn app_with(modules: Vec<Module>) -> App {
    let mut app = App::default();
    app.session.status = Status::Ready;
    app.session.session_id = Some("root".into());
    tools_hub::open(&mut app, &client());
    tools_hub::apply(&mut app, Ok(modules));
    app
}

fn client() -> Arc<Client> {
    Arc::new(Client::stub())
}

fn press(app: &mut App, code: KeyCode) {
    tools_hub::handle_key(app, &client(), KeyEvent::new(code, KeyModifiers::NONE));
}

fn screen(app: &mut App, width: u16, height: u16) -> String {
    let mut terminal = Terminal::new(TestBackend::new(width, height)).expect("terminal");
    terminal
        .draw(|frame| ui::tools_hub::draw(app, frame, frame.area()))
        .expect("draw");
    let buffer = terminal.backend().buffer().clone();
    (0..height)
        .map(|y| {
            (0..width)
                .map(|x| buffer[(x, y)].symbol())
                .collect::<String>()
                + "\n"
        })
        .collect()
}

#[test]
fn the_list_shows_each_module_and_the_keys_it_answers() {
    let mut app = app_with(vec![module("Store now\n  rules current 47")]);
    let text = screen(&mut app, 80, 24);
    assert!(text.contains("Tools"));
    assert!(text.contains("Memory"));
    assert!(text.contains("Sessions 3, current rules 47"));
    assert!(
        text.contains("Component pantry"),
        "the local pantry module registers:\n{text}"
    );
    for hint in ["↑↓ select", "Enter open", "r refresh", "Esc close"] {
        assert!(text.contains(hint), "missing hint {hint} in:\n{text}");
    }

    let mut app = app_with(vec![]);
    let text = screen(&mut app, 80, 24);
    assert!(
        text.contains("Component pantry"),
        "the pantry alone lists:\n{text}"
    );
    assert!(!text.contains("select"), "one row moves nothing:\n{text}");
}

#[test]
fn enter_opens_the_module_and_left_goes_back_to_the_list() {
    let mut app = app_with(vec![module("Store now\n  rules current 47")]);
    press(&mut app, KeyCode::Enter);
    let text = screen(&mut app, 80, 24);
    assert!(text.contains("Tools · Memory"));
    assert!(text.contains("rules current 47"));
    for hint in ["←/tab list", "r refresh", "Esc close"] {
        assert!(text.contains(hint), "missing hint {hint} in:\n{text}");
    }
    assert!(!text.contains("scroll"), "the text fits:\n{text}");
    press(&mut app, KeyCode::Left);
    assert!(screen(&mut app, 80, 24).contains("Enter open"));
}

#[test]
fn a_long_module_scrolls_and_stops_at_its_last_row() {
    let body = (1..=60)
        .map(|line| format!("  row-{line}"))
        .collect::<Vec<_>>()
        .join("\n");
    let mut app = app_with(vec![module(&body)]);
    press(&mut app, KeyCode::Enter);
    let top = screen(&mut app, 80, 24);
    assert!(top.contains("row-1 "), "first row on show:\n{top}");
    assert!(top.contains(" of 60"), "the title names the total:\n{top}");

    press(&mut app, KeyCode::Down);
    assert!(!screen(&mut app, 80, 24).contains("row-1 "));

    for _ in 0..20 {
        press(&mut app, KeyCode::PageDown);
    }
    let end = screen(&mut app, 80, 24);
    assert!(end.contains("row-60"), "the last row reads:\n{end}");
    assert!(end.contains("-60 of 60"));

    // The paint clamped the overshoot, so one step up moves at once.
    press(&mut app, KeyCode::Up);
    assert!(!screen(&mut app, 80, 24).contains("row-60"));
}

#[test]
fn every_key_stays_on_show_on_a_narrow_screen() {
    let body = vec!["  row"; 60].join("\n");
    for width in [50, 60, 80, 120] {
        let mut app = app_with(vec![module(&body)]);
        press(&mut app, KeyCode::Enter);
        let text = screen(&mut app, width, 24);
        for hint in [
            "↑↓ scroll",
            "PgUp/PgDn page",
            "←/tab list",
            "r refresh",
            "Esc close",
        ] {
            assert!(text.contains(hint), "{width} cols, no {hint} in:\n{text}");
        }
    }
}

#[test]
fn a_wrapped_row_keeps_its_indent_and_stays_plain() {
    let tail = "the-end-of-the-row";
    let mut app = app_with(vec![module(&format!("  {} {tail}", "word ".repeat(30)))]);
    press(&mut app, KeyCode::Enter);
    let text = screen(&mut app, 80, 24);
    let row = text
        .lines()
        .find(|row| row.contains(tail))
        .expect("the tail");
    let start = row
        .find(|c: char| c.is_alphabetic() || c == '-')
        .expect("text");
    let first = text
        .lines()
        .find(|row| row.contains("word"))
        .expect("a row");
    let first_start = first.find("word").expect("text");
    assert_eq!(start, first_start, "the indent is kept:\n{text}");
}

#[test]
fn a_read_on_its_way_hides_the_refresh_key() {
    let mut app = App::default();
    app.session.status = Status::Ready;
    app.session.session_id = Some("root".into());
    tools_hub::open(&mut app, &client());
    app.tools_hub.loading = true;
    let text = screen(&mut app, 80, 24);
    assert!(text.contains("Reading the tools."));
    assert!(!text.contains("r refresh"), "r waits for the read:\n{text}");
    assert!(text.contains("Esc close"));
}

#[test]
fn a_failed_read_says_so_and_leaves_the_keys_on_show() {
    let mut app = app_with(vec![]);
    tools_hub::apply(&mut app, Err("method not found".to_owned()));
    let text = screen(&mut app, 80, 24);
    assert!(text.contains("Failed to read the tools: method not found"));
    assert!(
        text.contains("Component pantry"),
        "the local module stays on a failed read:\n{text}"
    );
    assert!(text.contains("Enter open"), "the pantry opens:\n{text}");
    assert!(text.contains("r refresh"));
    assert!(text.contains("Esc close"));
}

#[test]
fn the_pantry_module_opens_the_story_panel() {
    let mut app = app_with(vec![module("  body")]);
    press(&mut app, KeyCode::Down);
    press(&mut app, KeyCode::Enter);
    let text = screen(&mut app, 100, 30);
    assert!(
        text.contains("Tools · Component pantry · sheet:approval-card"),
        "the title names the open story:\n{text}"
    );
    assert!(
        text.contains("Sheet / sheet:banner"),
        "the list shows the stories:\n{text}"
    );
    for hint in [
        "↑↓ story",
        "PgUp/PgDn page",
        "←/tab list",
        "r refresh",
        "Esc close",
    ] {
        assert!(text.contains(hint), "missing hint {hint} in:\n{text}");
    }

    press(&mut app, KeyCode::Down);
    let text = screen(&mut app, 100, 30);
    assert!(
        text.contains("sheet:banner"),
        "the next story opens:\n{text}"
    );

    press(&mut app, KeyCode::Left);
    assert!(screen(&mut app, 100, 30).contains("Enter open"));
}

#[test]
fn a_failed_refresh_keeps_the_modules_on_screen() {
    let mut app = app_with(vec![module("  rules current 47")]);
    tools_hub::apply(&mut app, Err("gone".to_owned()));
    let text = screen(&mut app, 80, 24);
    assert!(text.contains("Sessions 3, current rules 47"));
    assert!(text.contains("Failed to read the tools: gone"));
}

#[test]
fn no_session_answers_in_a_plain_sentence() {
    let mut app = App::default();
    tools_hub::open(&mut app, &client());
    assert!(screen(&mut app, 80, 24).contains("No session attached."));
}

#[test]
fn the_modal_owns_the_keys_until_esc_or_q() {
    for key in [KeyCode::Esc, KeyCode::Char('q')] {
        let mut app = app_with(vec![module("  body")]);
        assert_eq!(app.focus(), Focus::ToolsHub);
        press(&mut app, key);
        assert_eq!(app.focus(), Focus::Composer);
    }
}

#[test]
fn the_command_runs_beside_a_busy_turn() {
    assert_eq!(commands::parse("/tools"), Some("/tools"));
    assert!(commands::is_side_channel("/tools"));
}

#[test]
fn the_answer_reads_older_and_newer_servers() {
    let modules = tools_hub::parse(&json!({
        "modules": [{"id": "memory", "title": "Memory", "later": 1}]
    }))
    .expect("an extra field and a missing one both read");
    assert_eq!(modules[0].title, "Memory");
    assert_eq!(modules[0].body, "");
    assert!(tools_hub::parse(&json!({"error": "nope"})).is_err());
}
