//! The statusline menu: click-opened, key ownership while open, rows and hints
//! (MTY-1252).

use crossterm::event::{KeyCode, KeyEvent, KeyModifiers};

use vibe_rs::app::App;
use vibe_rs::focus::Focus;
use vibe_rs::hints::{self, action, key};
use vibe_rs::status_menu;

fn key(code: KeyCode) -> KeyEvent {
    KeyEvent::new(code, KeyModifiers::NONE)
}

#[test]
fn toggle_flips_the_flag_for_the_bar_click() {
    let mut app = App::default();
    assert!(!app.status_menu.open);
    status_menu::toggle(&mut app);
    assert!(app.status_menu.open);
    assert_eq!(app.focus(), Focus::StatusMenu);
    status_menu::toggle(&mut app);
    assert!(!app.status_menu.open);
}

#[test]
fn alt_g_opens_the_menu_where_the_composer_owns_keys() {
    use crate::support::send_key;

    let mut app = App::default();
    assert!(!app.status_menu.open);
    send_key(
        &mut app,
        KeyEvent::new(KeyCode::Char('g'), KeyModifiers::ALT),
    );
    assert!(app.status_menu.open);
    assert_eq!(app.focus(), Focus::StatusMenu);
}

#[test]
fn alt_g_on_the_open_menu_closes_it() {
    use crate::support::send_key;

    let mut app = App::default();
    let alt_g = KeyEvent::new(KeyCode::Char('g'), KeyModifiers::ALT);
    send_key(&mut app, alt_g);
    assert!(app.status_menu.open);
    send_key(&mut app, alt_g);
    assert!(!app.status_menu.open);
}

#[test]
fn ctrl_g_still_requests_the_external_editor_with_the_menu_closed() {
    use crate::support::{ctrl, send_key};

    let mut app = App::default();
    send_key(&mut app, ctrl('g'));
    assert!(app.external_editor_requested);
    assert!(!app.status_menu.open);
}

#[test]
fn esc_closes_the_open_menu() {
    use crate::support::send_key;

    let mut app = App::default();
    status_menu::open(&mut app);
    assert!(app.status_menu.open);
    send_key(&mut app, key(KeyCode::Esc));
    assert!(!app.status_menu.open);
}

#[test]
fn any_other_key_while_open_closes_it_and_is_swallowed() {
    use crate::support::send_key;

    let mut app = App::default();
    status_menu::open(&mut app);
    send_key(&mut app, key(KeyCode::Char('x')));
    assert!(!app.status_menu.open);
    // The key did not run beneath the menu: the composer never saw it.
    assert!(app.chat_input.input.is_empty());
}

#[test]
fn the_hint_row_shows_i_open_then_alt_g_close_then_esc_close() {
    assert_eq!(
        status_menu::hints(),
        vec![
            ("i", action::OPEN),
            (key::ALT_G, action::CLOSE),
            hints::CLOSE
        ]
    );
}

#[test]
fn rows_carry_the_session_data_and_end_with_the_pid() {
    let mut app = App::default();
    app.agents.active_policy.display_name = "Ask".to_owned();
    app.model_picker.current_model = "devstral-small".to_owned();
    app.session.cwd = Some("/opt/proj".to_owned());
    app.session.session_id = Some("abc123".to_owned());
    app.session.tokens = (1500, 600_000);
    app.session.stats.session_prompt_tokens = 1000;
    app.session.stats.session_completion_tokens = 500;
    let rows = status_menu::rows(&app);
    assert!(rows.contains(&("agent", "ask".to_owned())));
    assert!(rows.contains(&("model", "devstral-small".to_owned())));
    assert!(rows.contains(&("cwd", "/opt/proj".to_owned())));
    assert!(rows.contains(&("session", "abc123".to_owned())));
    assert!(rows.contains(&("cost", "$0.00".to_owned())));
    assert!(rows.contains(&("context", "1.5k / 600k (0%)".to_owned())));
    assert!(rows.contains(&("tokens", "1.5k".to_owned())));
    let (label, value) = rows.last().expect("pid row");
    assert_eq!(*label, "pid");
    assert!(value.parse::<u32>().is_ok());
}

#[test]
fn unknown_data_drops_its_row_but_the_pid_stays() {
    let app = App::default();
    let rows = status_menu::rows(&app);
    assert_eq!(rows.len(), 1);
    assert_eq!(rows[0].0, "pid");
}

/// An app with the bottom bar painted once, and the column of "myproject" in it.
fn bar_app() -> (App, u16) {
    use crate::support::{bottom_bar_row, column};
    use vibe_rs::app::Status;

    let mut app = App::default();
    app.set_status(Status::Ready);
    app.session.cwd = Some("/tmp/myproject".into());
    app.session.tokens = (0, 600_000);
    let row = bottom_bar_row(&mut app, 40);
    let col = column(&row, "myproject");
    (app, col)
}

#[test]
fn a_chained_second_press_restores_the_menu_and_selects_the_word() {
    use crate::support::{click, down, send_mouse, up};
    use vibe_rs::selection::Granularity;

    let (mut app, col) = bar_app();
    click(&mut app, col, 0); // first bare click opens the menu
    assert!(app.status_menu.open);
    assert_eq!(app.status_menu.bar_click.map(|c| c.at), Some((col, 0)));

    send_mouse(&mut app, down(col, 0)); // chained second press restores the pre-click state
    assert!(!app.status_menu.open);
    assert!(app.status_menu.bar_click.is_none());
    assert_eq!(app.selection.granularity, Granularity::Word);

    send_mouse(&mut app, up(col, 0)); // the release arms the word copy
    assert!(app
        .selection
        .bottom_bar
        .as_ref()
        .is_some_and(|sel| sel.pending_copy));
}

#[test]
fn a_single_bare_click_keeps_the_menu_open() {
    use crate::support::click;

    let (mut app, col) = bar_app();
    click(&mut app, col, 0);
    assert!(app.status_menu.open);
    assert!(app.status_menu.bar_click.is_some());
}

#[test]
fn a_second_click_on_another_cell_still_toggles_the_menu() {
    use crate::support::click;

    let (mut app, col) = bar_app();
    click(&mut app, col, 0); // opens
    assert!(app.status_menu.open);
    click(&mut app, col + 1, 0); // a different cell is no chain: toggles closed
    assert!(!app.status_menu.open);
}

#[test]
fn a_chained_press_while_the_menu_was_already_open_leaves_it_open() {
    use crate::support::{click, down, send_mouse};

    let (mut app, col) = bar_app();
    status_menu::open(&mut app);
    click(&mut app, col, 0); // the bare click toggles it closed, recording was_open
    assert!(!app.status_menu.open);
    assert_eq!(app.status_menu.bar_click.map(|c| c.was_open), Some(true));

    send_mouse(&mut app, down(col, 0)); // the chained press restores the open state
    assert!(app.status_menu.open);
    assert!(app.status_menu.bar_click.is_none());
}
