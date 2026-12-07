//! The reasoning tail's latest line (MTY-1252), ported from the 2.x
//! thinking_progress tests.

use vibe_rs::thinking_progress::latest_line;

#[test]
fn latest_line_is_the_last_non_blank_line_flattened() {
    let text = "Premier point.\nDeuxième idée, déjà vérifiée 🤔\n\n   \n";
    assert_eq!(latest_line(text), "Deuxième idée, déjà vérifiée 🤔");
    assert_eq!(latest_line("avant\n\tvoilà\u{7}  là"), "voilà là");
    assert_eq!(latest_line("Je pense."), "Je pense.");
    assert_eq!(latest_line(""), "");
}

#[test]
fn latest_line_finds_the_last_line_of_a_huge_trace() {
    let text = format!("{}\nfin de la réflexion", "x".repeat(500_000));
    assert_eq!(latest_line(&text), "fin de la réflexion");
}

#[test]
fn latest_line_marks_a_line_longer_than_the_window_on_a_char_boundary() {
    // 4001 bytes: the window starts inside an `é` and must step to the next char.
    let text = format!("{}a", "é".repeat(2000));
    let line = latest_line(&text);
    assert!(line.starts_with('…'));
    assert!(line.ends_with("éa"));
    assert!(line.len() <= 1024 + '…'.len_utf8());
}

#[test]
fn an_entry_updated_patch_keeps_thinking_while_a_reasoning_entry_streams() {
    use serde_json::json;
    use vibe_rs::app::{App, Status};
    use vibe_rs::server::notification;

    use crate::support::notify;

    let mut app = App::default();
    app.set_session_id("session".into());
    app.set_status(Status::Generating {
        since: vibe_rs::clock::now(),
    });
    notify(
        &mut app,
        notification::HISTORY_ENTRY_ADDED,
        json!({
            "sessionId": "session",
            "entry": {
                "id": "reasoning-1",
                "type": "reasoning",
                "generationStatus": "in_progress",
                "text": "First line."
            }
        }),
    );
    assert_eq!(app.view.loading.label(), "Thinking");
    notify(
        &mut app,
        notification::HISTORY_ENTRY_UPDATED,
        json!({
            "sessionId": "session",
            "entryId": "reasoning-1",
            "patch": [{"op": "replace", "path": "/text", "value": "First line.\nSecond line."}]
        }),
    );
    assert_eq!(app.view.loading.label(), "Thinking");
    notify(
        &mut app,
        notification::HISTORY_ENTRY_UPDATED,
        json!({
            "sessionId": "session",
            "entryId": "reasoning-1",
            "patch": [{"op": "replace", "path": "/generationStatus", "value": "completed"}]
        }),
    );
    notify(
        &mut app,
        notification::HISTORY_ENTRY_UPDATED,
        json!({
            "sessionId": "session",
            "entryId": "reasoning-1",
            "patch": [{"op": "replace", "path": "/text", "value": "Done."}]
        }),
    );
    assert_eq!(app.view.loading.label(), "Generating");
}
