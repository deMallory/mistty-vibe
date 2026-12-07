//! MTY-1217 turn-level tests: the reasoning guard stops a model call whose
//! reasoning loops on itself, and a retryable provider failure parks the turn
//! with a waiting status until the outage budget runs out.

use serde_json::Value;
use serde_json::json;

use super::*;
use crate::core::config::{ProviderRetrySettings, ReasoningGuardSettings};

/// The line a looping model keeps coming back to.
const LOOP_LINE: &str = "I now genuinely recall that the answer was settled earlier, no!!";

fn guarded_config(max_wait_ms: u64) -> HarnessConfig {
    let mut config = config();
    config.settings.turn.reasoning_guard = Some(ReasoningGuardSettings::default_on());
    config.settings.turn.provider_retry = Some(ProviderRetrySettings { max_wait_ms });
    config
}

fn observations(step: &Value) -> &Value {
    &step["transition"]["observations"]
}

fn has_observation(step: &Value, kind: &str, code: Option<&str>) -> bool {
    observations(step)
        .as_array()
        .expect("observations are an array")
        .iter()
        .any(|o| {
            o["type"] == kind && code.map_or(true, |c| o["code"] == c || o["error"]["code"] == c)
        })
}

/// A completion result whose reasoning repeats `LOOP_LINE` six times.
fn looping_parts() -> Value {
    json!([{
        "type": "reasoning",
        "content": [{"type": "text", "text": format!("{LOOP_LINE}\n").repeat(6)}],
    }])
}

///
/// *Prepare*: A session with the reasoning guard on (2.x limits); a turn whose
/// first call's reasoning repeats one line six times.
/// *Do*: The looping call completes; then a second looping call completes.
/// *Assert*: The guard stops the first call (candidate discarded, call resent
/// with a note, turn still running); the second stop fails the turn with
/// `reasoning_loop`.
///
#[test]
fn a_repeating_reasoning_stream_is_stopped_by_the_guard() {
    // Prepare
    let mut session = HarnessSession::create(guarded_config(3_600_000)).expect("session creates");
    let started = accepted_value(session.apply(input(1, user_message("turn-1", "work", "queue"))));
    let action_id = dispatched_action_id(&started).to_string();

    // Do: the first looping call trips the guard
    let step = accepted_value(session.apply(input(2, completion(&action_id, looping_parts()))));

    // Assert: the call was stopped and resent with a note, the turn runs on
    assert_eq!(step["transition"]["turn"]["status"], "running");
    assert!(
        has_observation(&step, "agent_completion_candidate_discarded", None),
        "{}",
        observations(&step)
    );

    // Do: a second looping call trips the guard again
    let action_id = dispatched_action_id(&step).to_string();
    let step = accepted_value(session.apply(input(3, completion(&action_id, looping_parts()))));

    // Assert: the turn failed with the reasoning-loop code
    assert_eq!(step["transition"]["turn"]["status"], "failed");
    assert!(
        has_observation(&step, "turn_failed", Some("reasoning_loop")),
        "{}",
        observations(&step)
    );
}

///
/// *Prepare*: A session with a 3 s outage budget; a turn whose call fails with
/// a retryable 503.
/// *Do*: The 503 arrives twice (the Runtime resends the same call).
/// *Assert*: The first failure parks the turn with a `provider_outage_wait`
/// warning while it runs; the second, past the budget, fails the turn with the
/// provider error.
///
#[test]
fn a_provider_outage_parks_then_fails_past_the_budget() {
    // Prepare
    let mut session = HarnessSession::create(guarded_config(3_000)).expect("session creates");
    let started = accepted_value(session.apply(input(1, user_message("turn-1", "work", "queue"))));
    let action_id = dispatched_action_id(&started).to_string();
    let failed = |action_id: &str| {
        json!({
            "type": "completion_failed",
            "action_id": action_id,
            "error": {
                "code": "model_stream_failed",
                "message": "HTTP 503",
                "retryable": true,
                "details": {"retryCategory": "server_error"},
            },
        })
    };

    // Do: the first 503 parks the turn
    let step = accepted_value(session.apply(input(2, failed(&action_id))));

    // Assert: waiting status to the client, turn still running
    assert_eq!(step["transition"]["turn"]["status"], "running");
    assert!(
        has_observation(&step, "warning", Some("provider_outage_wait")),
        "{}",
        observations(&step)
    );

    // Do: the provider still fails, past the outage budget
    let step = accepted_value(session.apply(input(3, failed(&action_id))));

    // Assert: the turn failed with the provider error
    assert_eq!(step["transition"]["turn"]["status"], "failed");
    assert!(
        has_observation(&step, "turn_failed", Some("model_stream_failed")),
        "{}",
        observations(&step)
    );
}
