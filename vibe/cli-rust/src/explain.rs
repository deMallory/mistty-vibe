//! On-demand tool-call explanations: request, bounded cache, inline state.

use std::collections::{BTreeMap, HashMap, HashSet, VecDeque};
use std::sync::Arc;

use ratatui::style::Modifier;
use ratatui::text::{Line, Span};
use serde_json::Value;
use tokio::sync::mpsc;

use crate::app::App;
use crate::server::{method, Client, NarrationExplainParams, NarrationExplainResponse};
use crate::telemetry::{self, TelemetryEvent};
use crate::ui::markdown::LinkedLines;
use crate::ui::theme;
use crate::utils::text;

/// Cache bound; overflow evicts the oldest insertion.
const CACHE_CAP: usize = 64;

/// A settled explain request; `None` means the server had nothing to say.
pub enum ExplainEvent {
    Explained {
        entry_id: String,
        explanation: Option<String>,
    },
}

/// What the transcript renders under one effect row.
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum ExplainRow<'a> {
    /// Never requested: render nothing.
    None,
    /// Request in flight.
    Pending,
    /// The explanation text.
    Text(&'a str),
    /// Requested, but the server had nothing.
    Unavailable,
}

#[derive(Default)]
pub struct ExplainState {
    /// Channel back to the reducer; `None` before the event loop arms it.
    pub tx: Option<mpsc::Sender<ExplainEvent>>,
    /// Entry id -> explanation (`None` = requested, unavailable).
    cache: HashMap<String, Option<String>>,
    /// Insertion order, for oldest-first eviction at `CACHE_CAP`.
    order: VecDeque<String>,
    /// Entry ids with a request in flight.
    pending: HashSet<String>,
}

impl ExplainState {
    /// The row's inline state; never mutates the cache.
    pub fn row_for(&self, entry_id: &str) -> ExplainRow<'_> {
        if self.pending.contains(entry_id) {
            return ExplainRow::Pending;
        }
        match self.cache.get(entry_id) {
            Some(Some(text)) => ExplainRow::Text(text.as_str()),
            Some(None) => ExplainRow::Unavailable,
            None => ExplainRow::None,
        }
    }

    /// Mark `entry_id` in flight; false when its answer is cached or already pending.
    pub fn begin(&mut self, entry_id: &str) -> bool {
        if self.pending.contains(entry_id) || self.cache.contains_key(entry_id) {
            return false;
        }
        self.pending.insert(entry_id.to_owned());
        true
    }

    fn store(&mut self, entry_id: String, explanation: Option<String>) {
        if !self.cache.contains_key(&entry_id) {
            self.order.push_back(entry_id.clone());
            while self.order.len() > CACHE_CAP {
                if let Some(evicted) = self.order.pop_front() {
                    self.cache.remove(&evicted);
                }
            }
        }
        self.cache.insert(entry_id, explanation);
    }
}

/// A right-click on a transcript row: explain that shell call. Anything else
/// (no entry under the pointer, non-shell entry, already requested) is a no-op.
pub fn request_at(app: &mut App, client: &Arc<Client>, row: u16) {
    let Some(id) = app
        .view
        .entry_hitmap
        .iter()
        .find(|(top, bottom, _, _)| row >= *top && row < *bottom)
        .map(|(_, _, _, id)| id.clone())
    else {
        return;
    };
    let Some(raw) = app.view.transcript.entry_raw(&id).cloned() else {
        return;
    };
    if raw.pointer("/detail/kind").and_then(Value::as_str) != Some("shell") {
        return;
    }
    request(app, client, &id, &raw);
}

/// Spawn one explain request for `entry_id` unless one is cached or in flight.
fn request(app: &mut App, client: &Arc<Client>, entry_id: &str, raw: &Value) {
    let (Some(session_id), Some(tx)) =
        (app.session.session_id.clone(), app.view.explain.tx.clone())
    else {
        return;
    };
    if !app.view.explain.begin(entry_id) {
        return;
    }
    // The row gains its pending line now, so it re-measures now too.
    app.view.transcript.touch(entry_id);
    let kind = raw
        .pointer("/detail/kind")
        .and_then(Value::as_str)
        .unwrap_or("tool")
        .to_owned();
    let input = raw
        .pointer("/detail/display/message")
        .and_then(Value::as_str)
        .unwrap_or_default()
        .to_owned();
    let output = raw
        .pointer("/state/outputText")
        .and_then(Value::as_str)
        .map(|text| text.trim().to_owned())
        .filter(|text| !text.is_empty());
    let entry_id = entry_id.to_owned();
    let client = client.clone();
    crate::work::spawn(async move {
        let started = crate::clock::real_now();
        telemetry::send(
            &client,
            &session_id,
            TelemetryEvent {
                name: "vibe.tool_explain_requested",
                properties: props(&[("kind", Value::from(kind.as_str()))]),
            },
        );
        let explanation = match serde_json::to_value(NarrationExplainParams {
            session_id: session_id.clone(),
            kind: kind.clone(),
            input,
            output,
        }) {
            Ok(params) => client.request(method::NARRATION_EXPLAIN, params).await.ok(),
            Err(err) => {
                tracing::warn!(%err, "narration/explain params failed to serialize");
                None
            }
        }
        .and_then(|value| {
            serde_json::from_value::<NarrationExplainResponse>(value)
                .ok()
                .and_then(|response| response.explanation)
        });
        let latency_ms = (crate::clock::real_now() - started).as_millis() as u64;
        let outcome = if explanation.is_some() {
            "succeeded"
        } else {
            "unavailable"
        };
        telemetry::send(
            &client,
            &session_id,
            TelemetryEvent {
                name: "vibe.tool_explain_completed",
                properties: props(&[
                    ("kind", Value::from(kind.as_str())),
                    ("outcome", Value::from(outcome)),
                    ("latency_ms", Value::from(latency_ms)),
                ]),
            },
        );
        let _ = tx
            .send(ExplainEvent::Explained {
                entry_id,
                explanation,
            })
            .await;
    });
}

/// Record whether a shell call carried a model-supplied description: the
/// adoption signal for the bash `description` argument, one event per shell
/// effect added.
pub fn record_shell_description(app: &App, params: &Value) {
    let Some(entry) = params.get("entry") else {
        return;
    };
    if entry.pointer("/type").and_then(Value::as_str) != Some("effect")
        || entry.pointer("/detail/kind").and_then(Value::as_str) != Some("shell")
    {
        return;
    }
    let present = entry
        .pointer("/detail/display/description")
        .and_then(Value::as_str)
        .map(|description| !description.trim().is_empty())
        .unwrap_or(false);
    telemetry::record(
        app,
        "vibe.shell_description_present",
        props(&[("description_present", Value::from(present))]),
    );
}

fn props(pairs: &[(&str, Value)]) -> BTreeMap<String, Value> {
    pairs
        .iter()
        .map(|(key, value)| ((*key).to_owned(), value.clone()))
        .collect()
}

/// A settled request lands in the cache; the entry's revision bumps so the
/// row re-measures its new inline line.
pub fn apply_event(app: &mut App, event: ExplainEvent) {
    let ExplainEvent::Explained {
        entry_id,
        explanation,
    } = event;
    app.view.explain.pending.remove(&entry_id);
    app.view.explain.store(entry_id.clone(), explanation);
    app.view.transcript.touch(&entry_id);
}

/// The inline explanation rows under an effect header: `None` renders nothing.
/// The caller prefixes the gutter, so lines wrap to the width it leaves.
pub fn push_row(lines: &mut LinkedLines, row: ExplainRow<'_>, width: u16) {
    let available = usize::from(width).max(1);
    let push = |lines: &mut LinkedLines, text: &str, italic: bool| {
        let style = if italic {
            theme::muted_style().add_modifier(Modifier::ITALIC)
        } else {
            theme::muted_style()
        };
        for line in text::wrap_hard(text, available) {
            lines.push(Line::from(Span::styled(text::expand_tabs(&line), style)));
        }
    };
    match row {
        ExplainRow::None => {}
        ExplainRow::Pending => push(lines, "explaining…", true),
        ExplainRow::Text(text) => push(lines, text, false),
        ExplainRow::Unavailable => push(lines, "Explanation unavailable", true),
    }
}
