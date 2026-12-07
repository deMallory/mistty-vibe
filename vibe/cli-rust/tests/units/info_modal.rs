//! The info modal: opened from the statusline menu's `i`, key ownership while
//! open, and its rows (MTY-1252).

use crossterm::event::{KeyCode, KeyEvent, KeyModifiers};

use vibe_rs::app::{App, Severity};
use vibe_rs::focus::Focus;
use vibe_rs::hints;
use vibe_rs::ui::notice::Notice;
use vibe_rs::{info_modal, status_menu};

fn key(code: KeyCode) -> KeyEvent {
    KeyEvent::new(code, KeyModifiers::NONE)
}

#[test]
fn the_i_key_closes_the_menu_and_opens_the_modal() {
    use crate::support::send_key;

    let mut app = App::default();
    status_menu::open(&mut app);
    send_key(&mut app, key(KeyCode::Char('i')));
    assert!(!app.status_menu.open);
    assert!(app.info_modal.open);
    assert_eq!(app.focus(), Focus::InfoModal);
}

#[test]
fn the_modal_wins_focus_over_the_status_menu() {
    let mut app = App::default();
    status_menu::open(&mut app);
    info_modal::open(&mut app);
    assert_eq!(app.focus(), Focus::InfoModal);
}

#[test]
fn any_key_while_the_modal_is_open_closes_it_and_is_swallowed() {
    use crate::support::send_key;

    let mut app = App::default();
    info_modal::open(&mut app);
    send_key(&mut app, key(KeyCode::Esc));
    assert!(!app.info_modal.open);
    info_modal::open(&mut app);
    send_key(&mut app, key(KeyCode::Char('x')));
    assert!(!app.info_modal.open);
    // The key did not run beneath the modal: the composer never saw it.
    assert!(app.chat_input.input.is_empty());
}

#[test]
fn every_other_menu_key_still_just_closes_the_menu() {
    use crate::support::send_key;

    let mut app = App::default();
    status_menu::open(&mut app);
    send_key(&mut app, key(KeyCode::Char('x')));
    assert!(!app.status_menu.open);
    assert!(!app.info_modal.open);
}

#[test]
fn the_modal_hint_row_shows_esc_close_only() {
    assert_eq!(info_modal::hints(), vec![hints::CLOSE]);
}

#[test]
fn rows_hold_the_banner_info_then_promo_then_notice() {
    let mut app = App::default();
    assert_eq!(info_modal::rows(&app, 60).len(), 3);
    app.view.promo = Some("Try the desktop app".to_owned());
    assert_eq!(info_modal::rows(&app, 60).len(), 5);
    app.overlays.notice = Some(Notice::new(Severity::Information, "Copied", None));
    assert_eq!(info_modal::rows(&app, 60).len(), 7);
}
