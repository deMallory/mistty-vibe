//! ADR 0033 talk hold on this surface: render the held flag, send the RPCs.
//! The app server owns the hold (ADR 0009); this client renders and requests.

use std::sync::Arc;

use serde_json::Value;

use super::submission::{new_message_id, NOTICE_TIMEOUT_SECS};
use crate::app::{App, Severity};
use crate::server::{
    method, Client, ContentBlock, PublicSessionState, TurnTalkMessageParams, TurnTalkOpenParams,
    TurnTalkResumeParams,
};
use crate::transcript::local;
use crate::ui;

/// Read the held flag off the snapshot's turns: the running turn with
/// `held: true`. Pre-0033 turns carry no `held` key, so they read unheld.
pub fn sync_held(app: &mut App, state: &PublicSessionState) {
    let held = state.turns.as_ref().is_some_and(|turns| {
        turns.iter().any(|turn| {
            turn.get("status").and_then(Value::as_str) == Some("in_progress")
                && turn.get("held").and_then(Value::as_bool) == Some(true)
        })
    });
    if held == app.session.turn_held {
        return;
    }
    app.session.turn_held = held;
    app.view.loading.set_held(held);
}

/// A turn boundary clears the hold: a new turn starts unheld and a settled
/// one releases it (ADR 0033).
pub fn turn_boundary(app: &mut App) {
    if !app.session.turn_held {
        return;
    }
    app.session.turn_held = false;
    app.view.loading.set_held(false);
}

/// The `/talk` command (ADR 0033): hold the running turn, or release it.
pub fn run(app: &mut App, client: &Arc<Client>, args: &str) {
    let args = args.trim();
    if args == "resume" {
        if !app.session.turn_held {
            ui::notice::show(
                app,
                Severity::Warning,
                "No talk is open: the turn is not held.",
                NOTICE_TIMEOUT_SECS,
            );
            return;
        }
        resume(app, client);
        return;
    }
    if !args.is_empty() {
        ui::notice::show(
            app,
            Severity::Warning,
            "/talk holds the running turn; /talk resume releases it.",
            NOTICE_TIMEOUT_SECS,
        );
        return;
    }
    if app.session.turn_held {
        ui::notice::show(
            app,
            Severity::Information,
            "The turn is already held for a talk; /talk resume releases it.",
            NOTICE_TIMEOUT_SECS,
        );
        return;
    }
    if talk_target(app).is_none() {
        local::add_command_result(
            &mut app.view.transcript,
            &new_message_id(),
            "Nothing is running. /talk holds a busy turn at its next tool boundary so you can talk to it without interrupting.",
        );
        return;
    }
    open(app, client);
}

/// Send one talk message inside the open hold and render it locally: the Core
/// stores the talk in the turn's context but emits no observation for it, so
/// the composer's message renders here.
pub fn send_message(app: &mut App, client: &Arc<Client>, text: &str) {
    if text.is_empty() {
        return;
    }
    let Some((session_id, turn_id)) = talk_target(app) else {
        return;
    };
    let message_id = new_message_id();
    local::add_message(&mut app.view.transcript, &message_id, "user", text);
    let text = text.to_owned();
    let client = Arc::clone(client);
    crate::work::spawn(async move {
        let params = TurnTalkMessageParams {
            idempotency_key: Some(message_id.clone()),
            session_id,
            expected_turn_id: turn_id,
            message: vec![ContentBlock::Text { text }],
            client_user_message_id: Some(message_id),
        };
        if let Ok(value) = serde_json::to_value(params) {
            let _ = client.request(method::TURN_TALK_MESSAGE, value).await;
        }
    });
}

/// The session and running turn a talk RPC addresses, or `None` when idle.
fn talk_target(app: &App) -> Option<(String, String)> {
    app.session
        .session_id
        .clone()
        .zip(app.session.active_turn_id.clone())
}

fn open(app: &mut App, client: &Arc<Client>) {
    let Some((session_id, turn_id)) = talk_target(app) else {
        return;
    };
    let client = Arc::clone(client);
    crate::work::spawn(async move {
        let params = TurnTalkOpenParams {
            session_id,
            expected_turn_id: turn_id,
        };
        if let Ok(value) = serde_json::to_value(params) {
            let _ = client.request(method::TURN_TALK_OPEN, value).await;
        }
    });
}

fn resume(app: &mut App, client: &Arc<Client>) {
    let Some((session_id, turn_id)) = talk_target(app) else {
        return;
    };
    let client = Arc::clone(client);
    crate::work::spawn(async move {
        let params = TurnTalkResumeParams {
            session_id,
            expected_turn_id: turn_id,
        };
        if let Ok(value) = serde_json::to_value(params) {
            let _ = client.request(method::TURN_TALK_RESUME, value).await;
        }
    });
}
