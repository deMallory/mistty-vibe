//! Wire types for `workflows/runs/watch`, `workflows/runs/updated` and
//! `workflows/control`, read leniently (ADR 0014): every field defaults, so an
//! older or newer app server still parses.

use serde::{Deserialize, Serialize};

/// One gate a run waits on; the only kind today is the user's answer.
#[derive(Clone, Debug, Default, PartialEq, Deserialize)]
#[serde(rename_all = "camelCase", default)]
pub struct WorkflowGateView {
    pub kind: String,
    pub message: String,
}

/// One admitted child of a run, from the plugin's journal.
#[derive(Clone, Debug, Default, PartialEq, Deserialize)]
#[serde(rename_all = "camelCase", default)]
pub struct WorkflowRunChildView {
    pub session_id: Option<String>,
    pub invocation_id: Option<String>,
    pub status: String,
    pub label: Option<String>,
    pub phase: Option<String>,
    pub model: Option<String>,
    pub duration_ms: u64,
    pub prompt_tokens: u64,
    pub completion_tokens: u64,
}

/// One `workflows/runs/updated` run.
#[derive(Clone, Debug, Default, PartialEq, Deserialize)]
#[serde(rename_all = "camelCase", default)]
pub struct WorkflowRunView {
    pub run_id: String,
    pub display_name: String,
    pub workflow_name: String,
    pub status: String,
    pub phases: Vec<String>,
    pub current_phase: Option<String>,
    pub phase_states: Vec<String>,
    pub description: Option<String>,
    pub agents_admitted: u64,
    pub agent_budget: u64,
    pub created_at: f64,
    pub settled_at: Option<f64>,
    pub elapsed_ms: u64,
    pub error: Option<String>,
    pub pause_message: Option<String>,
    pub gates: Vec<WorkflowGateView>,
    pub children: Vec<WorkflowRunChildView>,
}

impl WorkflowRunView {
    /// The run waits on the user, so its gates can be answered.
    pub fn awaiting(&self) -> bool {
        self.status == "awaiting_user" && !self.gates.is_empty()
    }
}

/// `workflows/runs/updated` params: every run, newest first.
#[derive(Clone, Debug, Default, PartialEq, Deserialize)]
#[serde(rename_all = "camelCase", default)]
pub struct WorkflowRunsUpdated {
    pub runs: Vec<WorkflowRunView>,
}

/// `workflows/control` params; a gate answer is a `resume`.
#[derive(Clone, Debug, PartialEq, Eq, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct WorkflowControlParams {
    pub session_id: String,
    pub run_id: String,
    pub action: WorkflowControlAction,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize)]
#[serde(rename_all = "camelCase")]
pub enum WorkflowControlAction {
    Pause,
    Stop,
    Resume,
}

/// `workflows/control` answer.
#[derive(Clone, Debug, Default, PartialEq, Deserialize)]
#[serde(rename_all = "camelCase", default)]
pub struct WorkflowControlResponse {
    pub ok: bool,
    pub message: Option<String>,
}
