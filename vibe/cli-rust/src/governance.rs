//! The client half of the governance status feed (MTY-1234).
//!
//! The app server owns the data (ADR 0016, ADR 0024): this module only asks
//! to watch the session (`governance/status/watch`) once per session and
//! reduces the pushed `governance/statusUpdated` notifications into a small
//! state the bottom bar renders. An empty provider list means the session is
//! not governed, and nothing is drawn. `phase` and `grants` ride the wire
//! but are not drawn in this slice, so they are not parsed.

use std::sync::Arc;

use serde::Deserialize;
use serde_json::{json, Value};

use crate::app::App;
use crate::server::{method, Client};

/// The ADR 0024 bounds, mirrored on parse: a misbehaving server cannot flood
/// the bar. The server applies the same bounds before pushing.
pub const MAX_PROVIDERS: usize = 4;
pub const MAX_GATES: usize = 8;

/// One provider entry of a `governance/statusUpdated` notification.
#[derive(Debug, Clone, PartialEq, Eq, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct Provider {
    pub source: String,
    #[serde(default)]
    pub mode: String,
    #[serde(default)]
    pub gates: Vec<Gate>,
    /// The server's own wording for what the mode refuses right now, or null
    /// when nothing is blocked. Rendered as-is; never recomputed here.
    pub blocks: Option<String>,
}

/// One gate of a provider: its name and whether it stands open.
#[derive(Debug, Clone, PartialEq, Eq, Deserialize)]
pub struct Gate {
    pub name: String,
    #[serde(default)]
    pub approved: bool,
}

/// The watched session's governance state; empty providers means ungoverned.
#[derive(Debug, Default)]
pub struct State {
    /// The session the watch was last sent for; `None` before the first one.
    pub watched: Option<String>,
    pub providers: Vec<Provider>,
}

/// The `governance/status/watch` request params for a session.
pub fn watch_params(session_id: &str) -> Value {
    json!({ "sessionId": session_id })
}

/// Send the watch for the session the app is on, once per session. The
/// answer is `{}`; the updates arrive as notifications. A server without the
/// feed answers an error, which is dropped: nothing is drawn then either.
pub fn subscribe(app: &mut App, client: &Arc<Client>) {
    let Some(session_id) = app.session.session_id.clone() else {
        return;
    };
    if app.governance.watched.as_deref() == Some(session_id.as_str()) {
        return;
    }
    app.governance.watched = Some(session_id.clone());
    let client = client.clone();
    crate::work::spawn(async move {
        let _ = client
            .request(method::GOVERNANCE_STATUS_WATCH, watch_params(&session_id))
            .await;
    });
}

/// Parse one `governance/statusUpdated` params value into `(sessionId,
/// providers)`, bounded to `MAX_PROVIDERS` providers and `MAX_GATES` gates
/// each. A malformed envelope returns `None`; a malformed provider entry
/// drops alone (the feed is display only).
pub fn parse(params: &Value) -> Option<(String, Vec<Provider>)> {
    let session_id = params.get("sessionId")?.as_str()?.to_owned();
    let raw = params.get("providers")?.as_array()?;
    let mut providers: Vec<Provider> = raw
        .iter()
        .take(MAX_PROVIDERS)
        .filter_map(|entry| serde_json::from_value::<Provider>(entry.clone()).ok())
        .collect();
    for provider in &mut providers {
        provider.gates.truncate(MAX_GATES);
    }
    Some((session_id, providers))
}

/// Reduce one `governance/statusUpdated` notification; updates for a session
/// the app is no longer on are dropped.
pub fn on_updated(app: &mut App, params: &Value) {
    let Some((session_id, providers)) = parse(params) else {
        return;
    };
    if app.session.session_id.as_deref() != Some(session_id.as_str()) {
        return;
    }
    app.governance.providers = providers;
}

/// The status line segment for the watched session: mode, gates and the
/// server's blocks text, one per provider. `None` when nothing is governed,
/// so the bar draws exactly as before.
pub fn segment(state: &State) -> Option<String> {
    if state.providers.is_empty() {
        return None;
    }
    Some(
        state
            .providers
            .iter()
            .map(provider_text)
            .collect::<Vec<_>>()
            .join(", "),
    )
}

/// One provider as `mode gate+ gate- ...` plus ` blocks: <text>` when the
/// server reports one; the source names the provider when it reports no mode.
fn provider_text(provider: &Provider) -> String {
    let mut text = if provider.mode.is_empty() {
        provider.source.clone()
    } else {
        provider.mode.clone()
    };
    for gate in &provider.gates {
        text.push(' ');
        text.push_str(&gate.name);
        text.push(if gate.approved { '+' } else { '-' });
    }
    if let Some(blocks) = &provider.blocks {
        text.push_str(" blocks: ");
        text.push_str(blocks);
    }
    text
}
