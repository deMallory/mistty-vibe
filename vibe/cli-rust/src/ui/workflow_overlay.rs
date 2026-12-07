//! The selected run's overlay, drawn in the workflow window's place: header,
//! phases, gates, children and any control failure (MTY-1232).

use ratatui::layout::Rect;
use ratatui::style::Modifier;
use ratatui::text::{Line, Span};
use ratatui::Frame;

use super::{theme, workflow_progress};
use crate::app::App;
use crate::utils::text::ellipsize;

/// Rows the overlay needs at `width`, capped.
pub fn content_rows(app: &App, width: u16, cap: u16) -> u16 {
    u16::try_from(lines(app, usize::from(width)).len().min(usize::from(cap))).unwrap_or(u16::MAX)
}

/// The framed overlay: the selected run's lines, key hints on the border.
pub fn draw(app: &mut App, f: &mut Frame, area: Rect, content: Rect) {
    app.rail.scroll_max = 0;
    let window_hints = crate::workflow_dock::hints(app);
    super::rail_window::frame(f, area, super::workflow_dock::title(app), &window_hints);
    let rows = lines(app, usize::from(content.width));
    for (row, line) in rows
        .into_iter()
        .take(usize::from(content.height))
        .enumerate()
    {
        f.buffer_mut()
            .set_line(content.x, content.y + row as u16, &line, content.width);
    }
}

/// The run's header, description, phases, gates, children and notice.
fn lines(app: &App, width: usize) -> Vec<Line<'static>> {
    let Some(run) = crate::workflow_dock::selected(app) else {
        return Vec::new();
    };
    let bold = theme::text(theme::foreground()).add_modifier(Modifier::BOLD);
    let text = theme::text(theme::foreground());
    let muted = theme::muted_style();
    let accent = theme::text(theme::text_accent());
    let pulse = workflow_progress::pulse((crate::clock::unix_now_seconds() * 1000.0) as u128);
    let mut lines = Vec::new();

    let name = if run.display_name.is_empty() {
        run.run_id.clone()
    } else {
        run.display_name.clone()
    };
    let clock = workflow_progress::format_elapsed(run.elapsed_ms);
    lines.push(Line::from(vec![
        Span::styled(name, bold),
        Span::styled(
            format!(
                " · {} · {} · {}/{}",
                run.status, clock, run.agents_admitted, run.agent_budget
            ),
            muted,
        ),
    ]));
    if let Some(description) = run.description.as_deref().filter(|d| !d.is_empty()) {
        lines.push(Line::styled(ellipsize(description, width), muted));
    }
    for (index, phase) in run.phases.iter().enumerate() {
        let state = run
            .phase_states
            .get(index)
            .map(String::as_str)
            .unwrap_or("");
        let (mark, style) = match state {
            "done" => ("✓", muted),
            "active" => (workflow_progress::run_mark("running", pulse, index), accent),
            _ => ("·", muted),
        };
        lines.push(Line::from(vec![
            Span::styled(format!("{mark} "), style),
            Span::styled(ellipsize(phase, width.saturating_sub(2)), text),
        ]));
    }
    for gate in &run.gates {
        lines.push(Line::from(vec![
            Span::styled("? ", accent),
            Span::styled(
                ellipsize(
                    &format!("waiting on you: {}", gate.message),
                    width.saturating_sub(2),
                ),
                text,
            ),
        ]));
    }
    for (index, child) in run.children.iter().enumerate() {
        lines.push(child_line(child, pulse, index, width));
    }
    if let Some(error) = run.error.as_deref().filter(|e| !e.is_empty()) {
        lines.push(Line::styled(
            ellipsize(&format!("error: {error}"), width),
            theme::text(theme::text_error()),
        ));
    }
    if let Some(notice) = app.workflows.notice.as_deref() {
        lines.push(Line::styled(ellipsize(notice, width), muted));
    }
    lines
}

/// One child row: its mark, label or invocation, status, tokens and duration.
fn child_line(
    child: &crate::server::WorkflowRunChildView,
    pulse: usize,
    row: usize,
    width: usize,
) -> Line<'static> {
    let mark = workflow_progress::run_mark(&child.status, pulse, row);
    let name = child
        .label
        .as_deref()
        .filter(|label| !label.is_empty())
        .or(child.invocation_id.as_deref().filter(|id| !id.is_empty()))
        .unwrap_or("?");
    let mut detail = format!("{name} · {}", child.status);
    if child.prompt_tokens > 0 || child.completion_tokens > 0 {
        detail.push_str(&format!(
            " · {} in / {} out",
            child.prompt_tokens, child.completion_tokens
        ));
    }
    if child.duration_ms > 0 {
        detail.push_str(&format!(
            " · {}",
            workflow_progress::format_elapsed(child.duration_ms)
        ));
    }
    Line::from(vec![
        Span::styled(format!("{mark} "), theme::text(theme::text_accent())),
        Span::styled(
            ellipsize(&detail, width.saturating_sub(2)),
            theme::muted_style(),
        ),
    ])
}

/// The overlay's line count for a run, for tests.
#[cfg(test)]
pub(crate) fn line_count(run: &crate::server::WorkflowRunView) -> usize {
    let mut app = App::default();
    app.workflows.runs = vec![run.clone()];
    app.workflows.list.select(0);
    lines(&app, 80).len()
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::server::{WorkflowGateView, WorkflowRunChildView, WorkflowRunView};

    #[test]
    fn the_overlay_lists_phases_gates_and_children() {
        let run = WorkflowRunView {
            run_id: "r1".to_owned(),
            display_name: "Ship it".to_owned(),
            status: "awaiting_user".to_owned(),
            phases: vec!["build".to_owned(), "publish".to_owned()],
            phase_states: vec!["done".to_owned(), "active".to_owned()],
            agents_admitted: 1,
            agent_budget: 8,
            gates: vec![WorkflowGateView {
                kind: "await_user".to_owned(),
                message: "approve?".to_owned(),
            }],
            children: vec![WorkflowRunChildView {
                label: Some("builder".to_owned()),
                status: "completed".to_owned(),
                prompt_tokens: 10,
                completion_tokens: 5,
                duration_ms: 42_000,
                ..Default::default()
            }],
            ..Default::default()
        };
        let count = line_count(&run);
        // header + 2 phases + gate + child.
        assert_eq!(count, 5);
    }
}
