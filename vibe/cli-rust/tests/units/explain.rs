//! Explain state: bounded cache, pending dedupe, event application, row states.

use vibe_rs::app::App;
use vibe_rs::explain::{apply_event, ExplainEvent, ExplainRow, ExplainState};

fn explained(id: &str, text: Option<&str>) -> ExplainEvent {
    ExplainEvent::Explained {
        entry_id: id.to_owned(),
        explanation: text.map(str::to_owned),
    }
}

#[test]
fn cache_is_bounded_and_evicts_oldest_first() {
    let mut app = App::default();
    for i in 0..65 {
        apply_event(&mut app, explained(&format!("e{i}"), Some("text")));
    }
    assert_eq!(app.view.explain.row_for("e0"), ExplainRow::None);
    assert_eq!(app.view.explain.row_for("e63"), ExplainRow::Text("text"));
    assert_eq!(app.view.explain.row_for("e64"), ExplainRow::Text("text"));
}

#[test]
fn pending_dedupes_until_the_answer_lands() {
    let mut state = ExplainState::default();
    assert!(state.begin("a"));
    assert!(
        !state.begin("a"),
        "a second request while pending is a no-op"
    );
    assert_eq!(state.row_for("a"), ExplainRow::Pending);
    let mut app = App::default();
    apply_event(&mut app, explained("a", Some("text")));
    assert_eq!(app.view.explain.row_for("a"), ExplainRow::Text("text"));
    assert!(
        !app.view.explain.begin("a"),
        "a cached answer is not re-requested"
    );
}

#[test]
fn row_states_follow_request_and_answer() {
    let mut app = App::default();
    assert_eq!(app.view.explain.row_for("x"), ExplainRow::None);
    assert!(app.view.explain.begin("x"));
    assert_eq!(app.view.explain.row_for("x"), ExplainRow::Pending);
    apply_event(&mut app, explained("x", Some("because")));
    assert_eq!(app.view.explain.row_for("x"), ExplainRow::Text("because"));
    apply_event(&mut app, explained("y", None));
    assert_eq!(app.view.explain.row_for("y"), ExplainRow::Unavailable);
}
