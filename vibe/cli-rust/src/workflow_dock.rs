//! The workflow dock: the rail's Workflows item and its window. The app
//! server's `workflows/runs/updated` pushes fill the run list; the window's
//! keys answer `workflows/control` (a gate answer is a `resume`) through the
//! session's MCP client (MTY-1232).

use std::sync::Arc;

use crossterm::event::{KeyCode, KeyEvent};
use serde_json::{json, Value};

use crate::app::App;
use crate::commands::CommandEvent;
use crate::hints::{self, action, key, Hint};
use crate::option_list::{MultiAction, OptionList};
use crate::server::request_error::describe;
use crate::server::{
    method, Client, WorkflowControlAction, WorkflowControlParams, WorkflowControlResponse,
    WorkflowRunsUpdated,
};

/// The dock's state: the runs the last push named (terminal ones dropped),
/// the list's highlight, whether the selected run's overlay shows, and the
/// last control failure.
#[derive(Default)]
pub struct WorkflowDock {
    pub runs: Vec<crate::server::WorkflowRunView>,
    pub list: OptionList<MultiAction>,
    /// The selected run's detail shows in the window's place while set.
    pub overlay: bool,
    /// The last `workflows/control` error, shown until the next push.
    pub notice: Option<String>,
}

/// Statuses that end a run; its row leaves the dock.
pub fn terminal(status: &str) -> bool {
    matches!(
        status,
        "completed" | "budget_limited" | "failed" | "interrupted"
    )
}

/// The selected run, if any.
pub fn selected(app: &App) -> Option<&crate::server::WorkflowRunView> {
    app.workflows.runs.get(app.workflows.list.selected())
}

/// Adopt one `workflows/runs/updated` push: terminal runs drop out, the
/// highlight stays on a row that still exists.
pub fn apply(dock: &mut WorkflowDock, params: &Value) {
    let updated: WorkflowRunsUpdated = crate::utils::json::read(params);
    dock.runs = updated
        .runs
        .into_iter()
        .filter(|run| !terminal(&run.status))
        .collect();
    let len = dock.runs.len();
    dock.list
        .select(len.saturating_sub(1).min(dock.list.selected()));
    if len == 0 {
        dock.overlay = false;
    }
    dock.notice = None;
}

/// Apply one push to the app.
pub fn on_updated(app: &mut App, params: &Value) {
    apply(&mut app.workflows, params);
}

/// Start watching the runs; the server pushes `workflows/runs/updated` from
/// the first watch and on every change.
pub fn watch(_app: &App, client: &Arc<Client>) {
    let client = client.clone();
    crate::work::spawn(async move {
        if let Err(error) = client
            .request(method::WORKFLOWS_RUNS_WATCH, json!({}))
            .await
        {
            tracing::debug!(%error, "workflow runs watch failed");
        }
    });
}

/// Pause, stop or answer the selected run through `workflows/control`; the
/// answer settles as the dock's notice line and one transcript row.
pub fn control(app: &mut App, client: &Arc<Client>, action: WorkflowControlAction) {
    let Some(run) = app
        .workflows
        .runs
        .get(app.workflows.list.selected())
        .cloned()
    else {
        return;
    };
    let Some(session_id) = app.session.session_id.clone() else {
        return;
    };
    let (verb, verb_past) = match action {
        WorkflowControlAction::Pause => ("pause", "paused"),
        WorkflowControlAction::Stop => ("stop", "stopped"),
        WorkflowControlAction::Resume => ("resume", "resumed"),
    };
    let name = if run.display_name.is_empty() {
        run.run_id.clone()
    } else {
        run.display_name.clone()
    };
    let params = WorkflowControlParams {
        session_id,
        run_id: run.run_id.clone(),
        action,
    };
    app.workflows.notice = None;
    let (client, tx) = (client.clone(), app.command_tx.clone());
    crate::work::spawn(async move {
        let value = serde_json::to_value(&params).unwrap_or_default();
        let event = match client.request(method::WORKFLOWS_CONTROL, value).await {
            Ok(value) => {
                let response: WorkflowControlResponse = crate::utils::json::read(&value);
                if response.ok {
                    CommandEvent::WorkflowControl {
                        ok: true,
                        text: format!("{verb_past} {name}"),
                    }
                } else {
                    CommandEvent::WorkflowControl {
                        ok: false,
                        text: response
                            .message
                            .unwrap_or_else(|| format!("{verb} {name}: refused")),
                    }
                }
            }
            Err(error) => CommandEvent::WorkflowControl {
                ok: false,
                text: format!("workflow {verb} failed: {}", describe(&error)),
            },
        };
        crate::input::deliver(tx, event).await;
    });
}

/// Mount one `workflows/control` answer: the dock's notice line, plus the ✓
/// or ✕ transcript row that keeps the record after the window closes.
pub fn settle_control(app: &mut App, id: &str, ok: bool, text: String) {
    app.workflows.notice = Some(text.clone());
    if ok {
        crate::transcript::local::add_command_status(&mut app.view.transcript, id, &text);
    } else {
        crate::transcript::local::add_command_error(&mut app.view.transcript, id, &text);
    }
}

/// The window's keys: arrows walk the runs, Enter opens the selected run's
/// overlay, `p`/`s`/`r` control it, Esc in the overlay goes back and Esc in
/// the list closes the window (false).
pub fn handle_key(app: &mut App, client: &Arc<Client>, key: KeyEvent) -> bool {
    let len = app.workflows.runs.len();
    let plain = key.modifiers.is_empty();
    let down = match key.code {
        KeyCode::Up => Some(false),
        KeyCode::Down => Some(true),
        KeyCode::Char('k') if plain => Some(false),
        KeyCode::Char('j') if plain => Some(true),
        _ => None,
    };
    if let Some(down) = down {
        app.workflows.list.step(down, len, true, |_| true);
        return true;
    }
    match key.code {
        KeyCode::Enter if len > 0 => {
            app.workflows.overlay = true;
            true
        }
        KeyCode::Esc if app.workflows.overlay => {
            app.workflows.overlay = false;
            true
        }
        KeyCode::Char('p') if plain => {
            control(app, client, WorkflowControlAction::Pause);
            true
        }
        KeyCode::Char('s') if plain => {
            control(app, client, WorkflowControlAction::Stop);
            true
        }
        KeyCode::Char('r') if plain => {
            control(app, client, WorkflowControlAction::Resume);
            true
        }
        KeyCode::Esc => false,
        _ => true,
    }
}

/// Every key the window answers, labeled for the frame's bottom border.
pub fn hints(app: &App) -> Vec<Hint> {
    let mut hints = vec![hints::NAVIGATE];
    if app.workflows.overlay {
        hints.push(hints::BACK);
    } else {
        hints.push((key::ENTER, action::OPEN));
    }
    if let Some(run) = selected(app) {
        match run.status.as_str() {
            "running" => hints.push(("p", action::PAUSE)),
            "paused" => hints.push(("r", action::RESUME)),
            _ => {}
        }
        if run.awaiting() {
            hints.push(("r", action::ANSWER));
        }
        if matches!(run.status.as_str(), "running" | "paused" | "awaiting_user") {
            hints.push(("s", action::STOP));
        }
    }
    hints.push(hints::CLOSE);
    hints
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::server::WorkflowRunView;
    use serde_json::json;

    fn run(run_id: &str, status: &str) -> WorkflowRunView {
        WorkflowRunView {
            run_id: run_id.to_owned(),
            status: status.to_owned(),
            ..Default::default()
        }
    }

    #[test]
    fn terminal_statuses_end_a_row() {
        assert!(terminal("completed"));
        assert!(terminal("budget_limited"));
        assert!(terminal("failed"));
        assert!(terminal("interrupted"));
        assert!(!terminal("running"));
        assert!(!terminal("awaiting_user"));
    }

    #[test]
    fn a_push_drops_terminal_runs_and_keeps_the_highlight_in_range() {
        let mut dock = WorkflowDock {
            runs: vec![
                run("a", "running"),
                run("b", "running"),
                run("c", "running"),
            ],
            ..Default::default()
        };
        dock.list.select(2);
        apply(
            &mut dock,
            &json!({"runs": [
                {"runId": "a", "status": "completed"},
                {"runId": "b", "status": "awaiting_user", "gates": [{"kind": "await_user", "message": "ok?"}]},
                {"runId": "c", "status": "running"}
            ]}),
        );
        let ids: Vec<&str> = dock.runs.iter().map(|run| run.run_id.as_str()).collect();
        assert_eq!(ids, ["b", "c"]);
        assert_eq!(dock.list.selected(), 1);
        assert!(dock.runs[0].awaiting());
    }

    #[test]
    fn an_empty_push_closes_the_overlay() {
        let mut dock = WorkflowDock {
            runs: vec![run("a", "running")],
            overlay: true,
            ..Default::default()
        };
        apply(&mut dock, &json!({"runs": []}));
        assert!(dock.runs.is_empty());
        assert!(!dock.overlay);
        assert_eq!(dock.list.selected(), 0);
    }

    #[test]
    fn a_push_without_runs_reads_as_empty() {
        let mut dock = WorkflowDock {
            runs: vec![run("a", "running")],
            ..Default::default()
        };
        apply(&mut dock, &json!({}));
        assert!(dock.runs.is_empty());
    }

    #[test]
    fn control_actions_serialize_lowercase() {
        assert_eq!(
            serde_json::to_value(WorkflowControlAction::Pause).unwrap(),
            json!("pause")
        );
        assert_eq!(
            serde_json::to_value(WorkflowControlAction::Stop).unwrap(),
            json!("stop")
        );
        assert_eq!(
            serde_json::to_value(WorkflowControlAction::Resume).unwrap(),
            json!("resume")
        );
    }

    #[test]
    fn control_params_carry_the_session_and_run() {
        let params = WorkflowControlParams {
            session_id: "s1".to_owned(),
            run_id: "r1".to_owned(),
            action: WorkflowControlAction::Resume,
        };
        assert_eq!(
            serde_json::to_value(&params).unwrap(),
            json!({"sessionId": "s1", "runId": "r1", "action": "resume"})
        );
    }

    #[test]
    fn hints_label_gate_answer_and_control_keys() {
        let mut app = App::default();
        app.workflows.runs = vec![run("r1", "awaiting_user")];
        app.workflows.runs[0].gates = vec![crate::server::WorkflowGateView {
            kind: "await_user".to_owned(),
            message: "ok?".to_owned(),
        }];
        let hints = hints(&app);
        assert!(hints.contains(&("r", action::ANSWER)));
        assert!(hints.contains(&("s", action::STOP)));
        assert!(hints.contains(&(key::ENTER, action::OPEN)));
        assert!(hints.contains(&hints::CLOSE));
    }

    #[test]
    fn settle_control_shows_the_notice_and_mounts_the_record() {
        let mut app = App::default();
        settle_control(&mut app, "id-1", true, "paused ship it".to_owned());
        assert_eq!(app.workflows.notice.as_deref(), Some("paused ship it"));
        let row = app.view.transcript.last_shown_row().unwrap();
        assert_eq!(row["role"], "command_status");
        assert_eq!(row["content"][0]["text"], "paused ship it");
        settle_control(&mut app, "id-2", false, "run is not live".to_owned());
        assert_eq!(app.workflows.notice.as_deref(), Some("run is not live"));
        let row = app.view.transcript.last_shown_row().unwrap();
        assert_eq!(row["role"], "command_error");
        assert_eq!(row["content"][0]["text"], "run is not live");
    }

    #[test]
    fn the_next_push_clears_the_notice() {
        let mut dock = WorkflowDock {
            runs: vec![run("a", "running")],
            notice: Some("paused a".to_owned()),
            ..Default::default()
        };
        apply(
            &mut dock,
            &json!({ "runs": [{ "runId": "a", "status": "paused" }] }),
        );
        assert_eq!(dock.notice, None);
    }
}
