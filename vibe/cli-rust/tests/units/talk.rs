//! /talk: command resolution, busy-turn dispatch, and held snapshots reducing into app state.

use std::sync::Arc;

use serde_json::{json, Value};
use tokio::sync::mpsc;
use vibe_rs::app::{App, Status};
use vibe_rs::commands::{argument_hint, is_side_channel, parse, submission, talk};
use vibe_rs::config;
use vibe_rs::server::{Client, PublicSessionState};
use vibe_rs::ui::loading::HELD_LOADING_STATUS;

use crate::feedback_support::notice_text;
use crate::support::{redraw, rows, settle};

struct Harness {
    app: App,
    client: Arc<Client>,
    frames: mpsc::UnboundedReceiver<Value>,
}

impl Harness {
    /// An idle session whose client records every frame it writes.
    fn idle() -> Self {
        let mut app = App::default();
        app.session.session_id = Some("session".into());
        app.session.status = Status::Ready;
        Self::finish(app)
    }

    /// A session mid-turn; `held` opens the talk hold on it.
    fn busy(held: bool) -> Self {
        let mut app = App::default();
        app.session.session_id = Some("session".into());
        app.session.active_turn_id = Some("turn".into());
        app.session.turn_held = held;
        app.set_status(Status::Generating {
            since: vibe_rs::clock::now(),
        });
        Self::finish(app)
    }

    fn finish(app: App) -> Self {
        let (client, frames) = Client::stub_answering();
        Self {
            app,
            client: Arc::new(client),
            frames,
        }
    }

    fn submit(&mut self, text: &str) -> bool {
        let (config_tx, _config_rx) = mpsc::channel::<config::Loaded>(1);
        self.app.chat_input.load_full_text(text.to_owned());
        submission::submit(&mut self.app, &self.client, &config_tx)
    }

    /// Frames written so far, once spawned requests had a chance to run.
    async fn sent(&mut self) -> Vec<Value> {
        settle().await;
        std::iter::from_fn(|| self.frames.try_recv().ok()).collect()
    }
}

#[test]
fn talk_resolves_like_a_side_channel_command_with_resume_arguments() {
    assert_eq!(parse("/talk"), Some("/talk"));
    assert_eq!(parse("/TALK resume"), Some("/talk"));
    assert!(is_side_channel("/talk"), "its only use case is a busy turn");
    assert_eq!(argument_hint(Some('/'), "talk "), Some("[resume]"));
}

#[tokio::test]
async fn talk_opens_the_hold_on_the_running_turn_while_busy() {
    let mut harness = Harness::busy(false);

    assert!(!harness.submit("/talk"));
    assert_eq!(
        notice_text(&harness.app),
        None,
        "busy is its use case, not a rejection"
    );

    let frames = harness.sent().await;
    assert_eq!(frames.len(), 1);
    assert_eq!(frames[0]["method"], "turn/talk/open");
    assert_eq!(frames[0]["params"]["sessionId"], "session");
    assert_eq!(frames[0]["params"]["expectedTurnId"], "turn");
}

#[tokio::test]
async fn a_prompt_while_held_talks_into_the_turn_instead_of_queueing() {
    let mut harness = Harness::busy(true);

    assert!(!harness.submit("how is it going?"));

    let frames = harness.sent().await;
    assert_eq!(frames.len(), 1, "nothing is enqueued while held");
    assert_eq!(frames[0]["method"], "turn/talk/message");
    let params = &frames[0]["params"];
    assert_eq!(params["expectedTurnId"], "turn");
    assert_eq!(params["message"][0]["text"], "how is it going?");
    let id = params["clientUserMessageId"].as_str().expect("entry id");
    assert_eq!(params["idempotencyKey"], json!(id));
    assert!(
        harness.app.view.transcript.contains(id),
        "the composer's row renders locally"
    );
    assert!(harness.app.queue.is_empty());
}

#[tokio::test]
async fn talk_resume_releases_the_hold_the_turn_carries() {
    let mut harness = Harness::busy(true);

    assert!(!harness.submit("/talk resume"));

    let frames = harness.sent().await;
    assert_eq!(frames.len(), 1);
    assert_eq!(frames[0]["method"], "turn/talk/resume");
    assert_eq!(frames[0]["params"]["expectedTurnId"], "turn");
}

#[tokio::test]
async fn talk_resume_without_a_hold_warns_and_sends_nothing() {
    let mut harness = Harness::busy(false);

    assert!(!harness.submit("/talk resume"));

    assert!(notice_text(&harness.app)
        .expect("a warning")
        .contains("No talk is open"));
    assert!(harness.sent().await.is_empty());
}

#[tokio::test]
async fn a_bare_talk_while_already_held_says_so() {
    let mut harness = Harness::busy(true);

    assert!(!harness.submit("/talk"));

    assert!(notice_text(&harness.app)
        .expect("a notice")
        .contains("already held"));
    assert!(harness.sent().await.is_empty());
}

#[tokio::test]
async fn talk_with_nothing_running_explains_the_hold() {
    let mut harness = Harness::idle();

    assert!(!harness.submit("/talk"));

    assert_eq!(notice_text(&harness.app), None);
    assert!(harness.sent().await.is_empty());
    let screen = rows(&redraw(&mut harness.app)).join("\n");
    assert!(screen.contains("Nothing is running"), "{screen}");
    assert!(screen.contains("/talk holds a busy turn"), "{screen}");
}

/// A same-session snapshot whose one turn is `status`, flagged `held` or not.
fn snapshot(status: &str, held: bool) -> PublicSessionState {
    let mut turn = json!({"id": "turn", "sessionId": "session", "status": status});
    if held {
        turn["held"] = json!(true);
    }
    serde_json::from_value(json!({
        "eventId": 5,
        "session": {"id": "session"},
        "history": [],
        "turns": [turn],
    }))
    .expect("state")
}

#[test]
fn a_held_running_turn_latches_the_flag_and_the_label() {
    let mut app = App::default();
    app.view.loading.set_label("Heartbeat");

    talk::sync_held(&mut app, &snapshot("in_progress", true));

    assert!(app.session.turn_held);
    assert_eq!(app.view.loading.label(), HELD_LOADING_STATUS);

    // A heartbeat describes work that is not running; the held label latches.
    app.view.loading.set_label("Heartbeat");
    assert_eq!(app.view.loading.label(), HELD_LOADING_STATUS);

    talk::sync_held(&mut app, &snapshot("in_progress", false));
    assert!(!app.session.turn_held);
    assert_eq!(
        app.view.loading.label(),
        "Heartbeat",
        "release restores the label the turn carried"
    );
}

#[test]
fn a_turn_without_the_held_flag_reads_unheld() {
    let mut app = App::default();
    talk::sync_held(&mut app, &snapshot("in_progress", false));
    assert!(!app.session.turn_held);
    assert_ne!(app.view.loading.label(), HELD_LOADING_STATUS);
}

#[test]
fn a_completed_turn_never_holds_even_flagged() {
    let mut app = App::default();
    talk::sync_held(&mut app, &snapshot("completed", true));
    assert!(!app.session.turn_held);
}

#[test]
fn a_turn_boundary_releases_the_hold() {
    let mut app = App::default();
    talk::sync_held(&mut app, &snapshot("in_progress", true));
    assert!(app.session.turn_held);

    talk::turn_boundary(&mut app);

    assert!(!app.session.turn_held);
    assert_ne!(app.view.loading.label(), HELD_LOADING_STATUS);

    // A boundary on an unheld turn changes nothing.
    talk::turn_boundary(&mut app);
    assert!(!app.session.turn_held);
}
