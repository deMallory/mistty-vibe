//! The workflow dock window: the run list, or the selected run's overlay in
//! its place (MTY-1232). Every key the window answers is labeled on the
//! frame's bottom border.

use ratatui::layout::Rect;
use ratatui::style::Modifier;
use ratatui::text::{Line, Span};
use ratatui::Frame;

use super::{list_cursor, theme, workflow_overlay, workflow_progress};
use crate::app::App;
use crate::utils::text::ellipsize;

/// Rows the content needs at `width`, up to `cap`: one per run, plus the
/// control notice line, or the overlay's lines for the selected one.
pub fn content_rows(app: &App, width: u16, cap: u16) -> u16 {
    let rows = match app.workflows.overlay {
        true => usize::from(workflow_overlay::content_rows(app, width, cap)),
        false => (app.workflows.runs.len() + usize::from(app.workflows.notice.is_some()))
            .min(usize::from(cap)),
    };
    u16::try_from(rows).unwrap_or(u16::MAX)
}

/// `Workflows 3`, or the overlay's run: its bold display name and its status.
pub fn title(app: &App) -> Vec<Span<'static>> {
    let bold = theme::text(theme::foreground()).add_modifier(Modifier::BOLD);
    let muted = theme::muted_style();
    if app.workflows.overlay {
        if let Some(run) = crate::workflow_dock::selected(app) {
            let name = if run.display_name.is_empty() {
                run.run_id.clone()
            } else {
                run.display_name.clone()
            };
            return vec![
                Span::styled(name, bold),
                Span::styled(format!(" {}", run.status), muted),
            ];
        }
    }
    vec![
        Span::styled("Workflows".to_owned(), bold),
        Span::styled(format!(" {}", app.workflows.runs.len()), muted),
    ]
}

/// The framed window with the run list, or the selected run's overlay.
pub fn draw(app: &mut App, f: &mut Frame, area: Rect, content: Rect) {
    if app.workflows.overlay && !app.workflows.runs.is_empty() {
        return workflow_overlay::draw(app, f, area, content);
    }
    app.rail.scroll_max = 0;
    let list_hints = crate::workflow_dock::hints(app);
    super::rail_window::frame(f, area, title(app), &list_hints);
    list(app, f, content);
}

/// One row per run: its status mark, display name, status and elapsed clock;
/// the highlighted row sits on the list-cursor bar. The control notice, when
/// set, takes the first free row under the runs.
fn list(app: &mut App, f: &mut Frame, content: Rect) {
    let rows = app.workflows.runs.len();
    let options = Rect {
        width: content.width.saturating_sub(2),
        ..content
    };
    let offset = app.workflows.list.layout_rows(rows, options);
    let pulse = workflow_progress::pulse((crate::clock::unix_now_seconds() * 1000.0) as u128);
    for (row, index) in (offset..rows).take(options.height.into()).enumerate() {
        let line_area = Rect {
            y: options.y + row as u16,
            height: 1,
            ..options
        };
        let highlighted = index == app.workflows.list.selected();
        if highlighted {
            list_cursor::paint(f, line_area);
        }
        let (text, _) = list_cursor::styles(highlighted);
        let glyph = match highlighted {
            true => text,
            false => theme::text(theme::text_accent()),
        };
        let run = &app.workflows.runs[index];
        let mark = workflow_progress::run_mark(&run.status, pulse, index);
        let name = if run.display_name.is_empty() {
            run.run_id.as_str()
        } else {
            run.display_name.as_str()
        };
        let clock = workflow_progress::format_elapsed(run.elapsed_ms);
        let row_text = ellipsize(
            &format!("{name} · {} · {clock}", run.status),
            usize::from(line_area.width.saturating_sub(2)),
        );
        let line = Line::from(vec![
            Span::styled(format!("{mark} "), glyph),
            Span::styled(row_text, text),
        ]);
        f.buffer_mut()
            .set_line(line_area.x, line_area.y, &line, line_area.width);
    }
    if let Some(notice) = app.workflows.notice.as_deref() {
        let shown = rows.saturating_sub(offset).min(usize::from(options.height));
        if shown < usize::from(options.height) {
            let line = Line::styled(
                ellipsize(notice, usize::from(options.width)),
                theme::muted_style(),
            );
            f.buffer_mut()
                .set_line(options.x, options.y + shown as u16, &line, options.width);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::server::WorkflowRunView;

    #[test]
    fn list_rows_count_the_notice_line() {
        let mut app = App::default();
        app.workflows.runs = vec![WorkflowRunView {
            run_id: "r1".to_owned(),
            status: "running".to_owned(),
            ..Default::default()
        }];
        assert_eq!(content_rows(&app, 80, 10), 1);
        app.workflows.notice = Some("paused ship it".to_owned());
        assert_eq!(content_rows(&app, 80, 10), 2);
        // The cap still bounds rows plus the notice.
        app.workflows.runs = vec![WorkflowRunView::default(); 9];
        assert_eq!(content_rows(&app, 80, 10), 10);
    }
}
