//! MTY-1234: the governance status feed the client watches and renders.

use serde_json::json;

use vibe_rs::governance::{self, Gate, Provider, State};

fn provider(mode: &str, gates: &[(&str, bool)], blocks: Option<&str>) -> Provider {
    Provider {
        source: "mistty-gates".into(),
        mode: mode.into(),
        gates: gates
            .iter()
            .map(|(name, approved)| Gate {
                name: name.to_string(),
                approved: *approved,
            })
            .collect(),
        blocks: blocks.map(str::to_string),
    }
}

#[test]
fn watch_params_carry_the_session_id() {
    assert_eq!(
        governance::watch_params("abc"),
        json!({ "sessionId": "abc" })
    );
}

#[test]
fn parse_reads_providers_and_drops_a_malformed_entry() {
    let params = json!({
        "sessionId": "s1",
        "providers": [
            { "source": "mistty-gates", "mode": "work",
              "gates": [{ "name": "plan", "approved": true }], "blocks": null },
            "not an object",
        ],
    });
    let (session_id, providers) = governance::parse(&params).unwrap();
    assert_eq!(session_id, "s1");
    assert_eq!(providers.len(), 1);
    assert_eq!(providers[0].mode, "work");
    assert_eq!(providers[0].gates[0].name, "plan");
    assert!(providers[0].gates[0].approved);
    assert_eq!(providers[0].blocks, None);
}

#[test]
fn parse_rejects_a_malformed_envelope() {
    assert!(governance::parse(&json!({ "providers": [] })).is_none());
    assert!(governance::parse(&json!({ "sessionId": "s1" })).is_none());
    assert!(governance::parse(&json!({ "sessionId": "s1", "providers": {} })).is_none());
}

#[test]
fn parse_bounds_providers_and_gates_like_the_server() {
    let raw_providers: Vec<_> = (0..6)
        .map(|index| {
            json!({
                "source": format!("hook-{index}"),
                "gates": (0..10).map(|gate| json!({ "name": format!("g{gate}") })).collect::<Vec<_>>(),
            })
        })
        .collect();
    let params = json!({ "sessionId": "s1", "providers": raw_providers });
    let (_, providers) = governance::parse(&params).unwrap();
    assert_eq!(providers.len(), governance::MAX_PROVIDERS);
    assert!(providers
        .iter()
        .all(|p| p.gates.len() == governance::MAX_GATES));
}

#[test]
fn segment_is_none_when_ungoverned() {
    assert_eq!(governance::segment(&State::default()), None);
}

#[test]
fn review_mode_with_every_gate_open_still_shows_every_edit() {
    // Review mode has no gates, yet the server's blocks sentence stands.
    let state = State {
        watched: Some("s1".into()),
        providers: vec![provider("review", &[], Some("every edit"))],
    };
    assert_eq!(
        governance::segment(&state).as_deref(),
        Some("review blocks: every edit")
    );
}

#[test]
fn work_mode_with_every_gate_open_shows_no_blocks_text() {
    let state = State {
        watched: Some("s1".into()),
        providers: vec![provider("work", &[("plan", true), ("tests", true)], None)],
    };
    assert_eq!(
        governance::segment(&state).as_deref(),
        Some("work plan+ tests+")
    );
}

#[test]
fn work_mode_with_a_closed_gate_shows_the_servers_blocks_sentence() {
    let state = State {
        watched: Some("s1".into()),
        providers: vec![provider(
            "work",
            &[("plan", true), ("tests", false)],
            Some("source edits (test files are allowed), until the tests gate opens"),
        )],
    };
    assert_eq!(
        governance::segment(&state).as_deref(),
        Some(
            "work plan+ tests- blocks: source edits (test files are allowed), until the tests gate opens"
        )
    );
}

#[test]
fn segment_names_the_source_when_mode_is_empty_and_joins_providers() {
    let state = State {
        watched: Some("s1".into()),
        providers: vec![
            provider(
                "work",
                &[("plan", false)],
                Some("every edit but the plan, until the plan gate opens"),
            ),
            Provider {
                source: "team-board".into(),
                mode: String::new(),
                gates: vec![],
                blocks: None,
            },
        ],
    };
    assert_eq!(
        governance::segment(&state).as_deref(),
        Some("work plan- blocks: every edit but the plan, until the plan gate opens, team-board")
    );
}
