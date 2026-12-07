//! The Ctrl+P command palette: server-served rows, filtering, navigation and
//! accept (MTY-1252).

use crossterm::event::{KeyCode, KeyEvent, KeyModifiers};

use vibe_rs::app::App;
use vibe_rs::command_palette::{self, Item};
use vibe_rs::hints::{self, action, key};
use vibe_rs::input_modes::InputMode;
use vibe_rs::input_resources::InputResources;

fn resources() -> InputResources {
    let raw = serde_json::json!({
        "commands": [
            {"aliases": ["/help"], "description": "Show help message"},
            {"aliases": ["/model", "/m"], "description": "Select active model"},
            {"aliases": ["/theme"], "description": "Select theme"}
        ],
        "skills": [{"name": "memory", "description": "Store a memory record"}]
    });
    serde_json::from_value(raw).expect("valid InputResources")
}

fn app() -> App {
    let mut app = App::default();
    app.completion.input_resources = resources();
    app
}

fn key(code: KeyCode) -> KeyEvent {
    KeyEvent::new(code, KeyModifiers::NONE)
}

fn row(label: &str, description: &str) -> Item {
    Item::Row {
        label: label.to_owned(),
        description: description.to_owned(),
    }
}

#[test]
fn rows_come_from_the_server_only() {
    let app = app();
    assert_eq!(
        command_palette::entries(&app),
        vec![
            Item::Header("Commands"),
            row("/help", "Show help message"),
            row("/m", "Select active model"),
            row("/model", "Select active model"),
            row("/theme", "Select theme"),
            Item::Header("Skills"),
            row("/memory", "Store a memory record"),
        ]
    );
}

#[test]
fn an_empty_server_list_means_no_rows_and_no_builtin_fallback() {
    let app = App::default();
    assert_eq!(
        command_palette::entries(&app),
        vec![Item::Header("Commands")]
    );
}

#[test]
fn filter_keeps_a_header_only_above_its_first_kept_row() {
    let app = app();
    let items = command_palette::entries(&app);
    assert_eq!(
        command_palette::filter(&items, "MOD"),
        vec![
            Item::Header("Commands"),
            row("/m", "Select active model"),
            row("/model", "Select active model"),
        ]
    );
}

#[test]
fn navigate_skips_headers_and_clamps_at_both_ends() {
    let mut app = app();
    command_palette::open(&mut app);
    assert_eq!(app.command_palette.selected, 1);
    command_palette::handle_key(&mut app, key(KeyCode::Down));
    assert_eq!(app.command_palette.selected, 2);
    command_palette::handle_key(&mut app, key(KeyCode::Up));
    command_palette::handle_key(&mut app, key(KeyCode::Up));
    assert_eq!(app.command_palette.selected, 1);
}

#[test]
fn escape_clears_the_query_first_then_closes() {
    let mut app = app();
    command_palette::open(&mut app);
    command_palette::handle_key(&mut app, key(KeyCode::Char('m')));
    assert_eq!(app.command_palette.search.query, "m");
    command_palette::handle_key(&mut app, key(KeyCode::Esc));
    assert!(app.command_palette.open);
    assert!(app.command_palette.search.query.is_empty());
    command_palette::handle_key(&mut app, key(KeyCode::Esc));
    assert!(!app.command_palette.open);
}

#[test]
fn accept_loads_the_command_into_the_composer_and_parks_a_draft() {
    let mut app = app();
    app.chat_input.mode = InputMode::Prompt;
    app.chat_input.input = "a draft".to_owned();
    app.chat_input.cursor = 7;
    command_palette::open(&mut app);
    command_palette::handle_key(&mut app, key(KeyCode::Down));
    command_palette::handle_key(&mut app, key(KeyCode::Down));
    command_palette::handle_key(&mut app, key(KeyCode::Down));
    assert_eq!(app.command_palette.selected, 4);
    command_palette::handle_key(&mut app, key(KeyCode::Enter));
    assert!(!app.command_palette.open);
    assert_eq!(app.chat_input.mode, InputMode::Slash);
    assert_eq!(app.chat_input.full_text(), "/theme ");
    assert!(app.chat_input.stash.is_some());
}

#[test]
fn ctrl_p_opens_the_palette_in_the_composer() {
    use crate::support::{ctrl, send_key};

    let mut app = app();
    assert!(!app.command_palette.open);
    send_key(&mut app, ctrl('p'));
    assert!(app.command_palette.open);
    assert_eq!(app.focus(), vibe_rs::focus::Focus::CommandPalette);
}

#[test]
fn the_hint_row_names_the_keys_and_drops_select_when_no_row_shows() {
    let mut app = app();
    command_palette::open(&mut app);
    let row = command_palette::hints(&app);
    assert!(row.contains(&hints::NAVIGATE));
    assert!(row.contains(&hints::SELECT));
    assert!(row.contains(&(key::CTRL_P, action::CLOSE)));
    assert!(row.contains(&hints::SEARCH));
    assert!(row.contains(&hints::CANCEL));
    command_palette::handle_key(&mut app, key(KeyCode::Char('z')));
    command_palette::handle_key(&mut app, key(KeyCode::Char('z')));
    let row = command_palette::hints(&app);
    assert!(!row.contains(&hints::SELECT));
    assert!(row.contains(&hints::CANCEL));
}
