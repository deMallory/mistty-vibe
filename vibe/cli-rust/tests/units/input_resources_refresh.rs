//! The `@kind:` popup owes one `input/resources/read` per open: the flag is set
//! on the closed -> open transition and cleared when the read is sent.

use std::sync::Arc;

use vibe_rs::app::App;
use vibe_rs::completion_manager::{self, at_popup_transition};
use vibe_rs::server::Client;

#[test]
fn opening_an_at_popup_owes_one_reread() {
    assert_eq!(at_popup_transition(false, true, false), (true, true));
}

#[test]
fn a_popup_already_open_owes_nothing_new() {
    assert_eq!(at_popup_transition(true, true, true), (true, true));
    assert_eq!(at_popup_transition(true, true, false), (true, false));
}

#[test]
fn closing_the_popup_clears_the_owed_reread() {
    assert_eq!(at_popup_transition(true, false, true), (false, false));
    assert_eq!(at_popup_transition(false, false, false), (false, false));
}

fn app_with_input(text: &str) -> App {
    let mut app = App::default();
    app.chat_input.input = text.to_owned();
    app.chat_input.cursor = text.len();
    app
}

#[test]
fn typing_a_session_prefix_marks_the_popup_unread() {
    let mut app = app_with_input("@session:");
    completion_manager::refresh(&mut app);
    assert!(app.completion.at_popup_open);
    assert!(app.completion.at_popup_unread);
    // Refreshes while the popup stays open do not clear or re-owe it.
    completion_manager::refresh(&mut app);
    assert!(app.completion.at_popup_unread);
}

#[test]
fn sending_the_reread_clears_the_flag_and_a_reopen_owes_again() {
    let mut app = app_with_input("@session:");
    app.session.session_id = Some("s-1".to_owned());
    let client = Arc::new(Client::stub());
    completion_manager::refresh(&mut app);
    completion_manager::refresh_input_resources(&mut app, &client);
    assert!(!app.completion.at_popup_unread, "the read was sent");
    // Still open: nothing new owed.
    completion_manager::refresh(&mut app);
    completion_manager::refresh_input_resources(&mut app, &client);
    assert!(!app.completion.at_popup_unread);
    // Close the popup, then reopen it: one more read owed.
    app.chat_input.input = "hi".to_owned();
    app.chat_input.cursor = 2;
    completion_manager::refresh(&mut app);
    assert!(!app.completion.at_popup_open);
    assert!(!app.completion.at_popup_unread);
    app.chat_input.input = "@session:".to_owned();
    app.chat_input.cursor = "@session:".len();
    completion_manager::refresh(&mut app);
    assert!(
        app.completion.at_popup_unread,
        "a reopen owes one more read"
    );
}

#[test]
fn no_popup_no_reread() {
    let mut app = app_with_input("plain text");
    let client = Arc::new(Client::stub());
    completion_manager::refresh(&mut app);
    completion_manager::refresh_input_resources(&mut app, &client);
    assert!(!app.completion.at_popup_open);
    assert!(!app.completion.at_popup_unread);
}
