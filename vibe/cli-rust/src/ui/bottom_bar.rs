//! Bottom bar: four rows under the input: model, session with cwd, context
//! with cost (plus the usage gauge on the right), and the git row fed by the
//! app server's `workspace/git/statusUpdated` (MTY-1256). No git call runs in
//! the client. The sessions hint is a clickable button opening the Sessions
//! page, as Left does; the cwd's copy icon copies the whole path.

use ratatui::buffer::Buffer;
use ratatui::layout::Rect;
use ratatui::style::Style;
use ratatui::text::{Line, Span};
use ratatui::widgets::Paragraph;
use ratatui::Frame;

use super::bottom_bar_parts::{self, sessions_hint, spans};
use super::footer_fit::{self, Form, COPY_ICON, CWD_FLOOR, GAUGE_SEP};
use super::footer_gauge;
use super::theme;
use crate::app::App;
use crate::rail::nav::{self, Chrome};
use crate::selection::{cells, Granularity};
use crate::utils::paths::collapse_home;
use crate::utils::text::ellipsize;
use unicode_width::UnicodeWidthStr;

/// Between row segments.
const SEP: &str = " · ";
/// The branch glyph before the branch name (2.x statusline).
const BRANCH_GLYPH: char = '\u{2387}';
/// The worktree glyph before its name (2.x statusline).
const WORKTREE_GLYPH: char = '\u{16830}';

/// What a click on a painted bar link does.
#[derive(Clone)]
pub enum BarLinkAction {
    /// Open the Sessions page, as Left does.
    OpenSessions,
    /// Copy the whole working directory.
    CopyPath(String),
}

/// A link painted in the bar this frame, for mouse click routing.
pub struct BarLink {
    pub area: Rect,
    pub action: BarLinkAction,
}

/// Which row of the bar a built row is.
#[derive(Clone, Copy, PartialEq, Eq)]
enum RowKind {
    Model,
    Session,
    Context,
    Git,
}

/// One bar row: left-aligned and right-aligned spans, plus its click affordances.
struct BarRow {
    kind: RowKind,
    left: Vec<Span<'static>>,
    right: Vec<Span<'static>>,
    /// Session row: the copy icon's span range within `left`.
    icon: Option<(usize, usize)>,
    /// Session row: the cwd's span range (with its letter) within `left`.
    cwd: Option<(usize, usize)>,
    /// Session row: the sessions button's span range within `left` (the hint's
    /// trailing separator excluded), clickable as Left.
    sessions: Option<(usize, usize)>,
    /// Context row: the context gauge's width within `left`.
    ctx_width: usize,
}

/// The rows the bottom bar takes, plus the match hints wrapped under it when
/// they do not fit beside the query.
pub fn height(app: &App, width: u16) -> u16 {
    rows(app, usize::from(width)).len() as u16
        + super::reverse_search::height(app, width).saturating_sub(1)
}

/// The bar's rows, top to bottom; rows with nothing to show are skipped.
fn rows(app: &App, width: usize) -> Vec<BarRow> {
    let mut out = Vec::new();
    if let Some(row) = model_row(app, width) {
        out.push(row);
    }
    out.push(session_row(app, width));
    if let Some(row) = context_row(app, width) {
        out.push(row);
    }
    if let Some(git) = app.git_status.as_ref() {
        if let Some(row) = git_row(git, width) {
            out.push(row);
        }
    }
    out
}

/// Row 1: the active model with its thinking level.
fn model_row(app: &App, width: usize) -> Option<BarRow> {
    let model = app.session.startup_config.active_model.as_str();
    if model.is_empty() || width == 0 {
        return None;
    }
    Some(BarRow {
        kind: RowKind::Model,
        left: vec![Span::styled(
            ellipsize(model, width),
            theme::text(theme::foreground()),
        )],
        right: Vec::new(),
        icon: None,
        cwd: None,
        sessions: None,
        ctx_width: 0,
    })
}

/// Row 2: the session title, then the cwd (with its copy icon once shortened)
/// and the governance segment, shrinking into the row's width.
fn session_row(app: &App, width: usize) -> BarRow {
    let muted = theme::muted_style();
    let text = theme::text(theme::foreground());
    let cwd = app
        .session
        .cwd
        .clone()
        .map(crate::replay::footer_cwd)
        .map(|cwd| collapse_home(&cwd))
        .unwrap_or_else(|| "-".into());
    let mut left = Vec::new();
    let mut budget = width;
    // Navigation mode's letter leads the cwd; the `← sessions` hint sits just before it and drops first when narrow.
    let cwd_letter =
        super::rail::chrome_letter(app, Chrome::Cwd).filter(|_| app.session.cwd.is_some());
    budget = budget.saturating_sub(cwd_letter.as_ref().map_or(0, Span::width));
    let name = app.terminal_notifier.session_name();
    // The icon takes its cell plus the space before it; it shows only once the cwd shortens.
    let icon_cost = 1 + COPY_ICON.width();
    let mut lead = Vec::new();
    if crate::sessions_page::left_opens_now(app) && app.session.cwd.is_some() {
        let hint = sessions_hint();
        let lead_width = hint.iter().map(Span::width).sum::<usize>();
        let name_width = if name.is_empty() {
            0
        } else {
            name.width() + SEP.width()
        };
        if budget >= lead_width + name_width + cwd.width().min(CWD_FLOOR + icon_cost) {
            lead = hint;
            budget -= lead_width;
        }
    }
    if !name.is_empty() && budget > SEP.width() {
        let w = name.width().min(budget - SEP.width());
        left.push(Span::styled(ellipsize(name, w), text));
        left.push(Span::styled(SEP, muted));
        budget = budget.saturating_sub(w + SEP.width());
    }
    // The sessions hint is a button: its span range, trailing separator excluded.
    let sessions_range = if lead.is_empty() {
        None
    } else {
        let from = left.len();
        left.extend(lead);
        Some((from, left.len().saturating_sub(1)))
    };
    let cwd_full = cwd.width();
    let shortened = cwd_full > budget.saturating_sub(icon_cost);
    let cwd_w = budget.saturating_sub(usize::from(shortened) * icon_cost);
    let cwd_start = left.len();
    left.extend(cwd_letter);
    left.push(Span::styled(footer_fit::elide_path(&cwd, cwd_w), muted));
    let cwd_range = Some((cwd_start, left.len()));
    let icon_range = if shortened && cwd_w >= 1 {
        left.push(Span::raw(" "));
        let from = left.len();
        left.push(Span::styled(COPY_ICON.to_owned(), text));
        Some((from, left.len() - from))
    } else {
        None
    };

    // MTY-1234: the session's governance status, muted like the rest of the row.
    if let Some(segment) = crate::governance::segment(&app.governance) {
        left.push(Span::styled(" ", muted));
        left.push(Span::styled(segment, muted));
    }
    BarRow {
        kind: RowKind::Session,
        left,
        right: Vec::new(),
        icon: icon_range,
        cwd: cwd_range,
        sessions: sessions_range,
        ctx_width: 0,
    }
}

/// Row 3: the context gauge with the session's cost on the left, the monthly
/// usage gauge on the right. Absent while there is nothing to show.
fn context_row(app: &App, width: usize) -> Option<BarRow> {
    let muted = theme::muted_style();
    let stats = &app.session.stats;
    let cost = stats.cost();
    let show_cost = stats.steps > 0 || stats.total_tokens() > 0 || cost > 0.0;
    let usage_forms = footer_gauge::usage_forms(crate::usage_gauge::footer_usage(app));
    let context_forms = footer_gauge::context_forms(
        app.session.tokens,
        app.session.context_unmeasured && app.subagents.viewed_subagent_id.is_none(),
    );
    let cost_label = show_cost.then(|| format!("cost ${cost:.2}"));
    if context_forms.is_empty() && usage_forms.is_empty() && cost_label.is_none() {
        return None;
    }
    let usage = widest_fitting(&usage_forms, width);
    let usage_width: usize = usage.iter().map(|(t, _)| t.width()).sum();
    let sep = if usage_width > 0 {
        GAUGE_SEP.width()
    } else {
        0
    };
    let left_budget = width.saturating_sub(usage_width + sep);
    let cost_width = cost_label
        .as_ref()
        .map(|label| label.width() + SEP.width())
        .unwrap_or(0);
    let letter =
        super::rail::chrome_letter(app, Chrome::Context).filter(|_| app.session.tokens.1 > 0);
    let letter_width = letter.as_ref().map_or(0, Span::width);
    let ctx = widest_fitting(
        &context_forms,
        left_budget.saturating_sub(cost_width + letter_width),
    );
    let ctx_width: usize = ctx.iter().map(|(t, _)| t.width()).sum();
    let ctx_width = if ctx_width > 0 {
        ctx_width + letter_width
    } else {
        0
    };
    let mut left: Vec<Span<'static>> = letter.filter(|_| ctx_width > 0).into_iter().collect();
    left.extend(spans(ctx));
    if let Some(label) = cost_label {
        if !left.is_empty() {
            left.push(Span::styled(SEP, muted));
        }
        left.push(Span::styled(label, muted));
    }
    Some(BarRow {
        kind: RowKind::Context,
        left,
        right: spans(usage),
        icon: None,
        cwd: None,
        sessions: None,
        ctx_width,
    })
}

/// Row 4: the fed git status (branch, PR, worktree, diffstat, markers),
/// dropping segments from the right until the row fits.
fn git_row(git: &crate::server::GitStatusView, width: usize) -> Option<BarRow> {
    let muted = theme::muted_style();
    let text = theme::text(theme::foreground());
    let mut segments: Vec<(String, Style)> = Vec::new();
    if let Some(branch) = &git.branch {
        segments.push((
            format!("{BRANCH_GLYPH} {branch}"),
            theme::text(theme::primary()),
        ));
    }
    if let Some(number) = git.pull_request {
        segments.push((format!("PR #{number}"), muted));
    }
    if let Some(worktree) = &git.worktree {
        segments.push((format!("{WORKTREE_GLYPH} {worktree}"), muted));
    }
    if git.insertions > 0 || git.deletions > 0 {
        segments.push((format!("(+{},-{})", git.insertions, git.deletions), text));
    }
    let markers: String = [
        (git.conflicts, '!'),
        (git.staged, '+'),
        (git.unstaged, '*'),
        (git.untracked, '?'),
    ]
    .into_iter()
    .filter_map(|(on, marker)| on.then_some(marker))
    .collect();
    if !markers.is_empty() {
        segments.push((markers, text));
    }
    let sep = SEP.width();
    while segments.iter().map(|(t, _)| t.width()).sum::<usize>()
        + sep * segments.len().saturating_sub(1)
        > width
        && !segments.is_empty()
    {
        segments.pop();
    }
    if segments.is_empty() {
        return None;
    }
    let mut left = Vec::new();
    for (index, (segment, style)) in segments.into_iter().enumerate() {
        if index > 0 {
            left.push(Span::styled(SEP, muted));
        }
        left.push(Span::styled(segment, style));
    }
    Some(BarRow {
        kind: RowKind::Git,
        left,
        right: Vec::new(),
        icon: None,
        cwd: None,
        sessions: None,
        ctx_width: 0,
    })
}

/// The widest form that fits `budget`; an empty form when none does.
fn widest_fitting(forms: &[Form], budget: usize) -> Form {
    forms
        .iter()
        .find(|form| form.iter().map(|(text, _)| text.width()).sum::<usize>() <= budget)
        .cloned()
        .unwrap_or_default()
}

pub fn draw(app: &mut App, f: &mut Frame, area: Rect) {
    let hints = super::reverse_search::height(app, area.width).saturating_sub(1);
    let below = Rect::new(
        area.x,
        area.y + area.height.saturating_sub(hints),
        area.width,
        hints,
    );
    super::reverse_search::draw_hints(app, f, below);
    let bar = Rect {
        height: area.height.saturating_sub(hints),
        ..area
    };
    crate::mouse::register_region(app, bar, crate::mouse::MouseTarget::BottomBar);
    let mut rows = rows(app, usize::from(bar.width));
    // The quit confirm and the history search line take the last row's slot.
    let status_line = app
        .quit
        .active()
        .map(|pending| {
            let extra = if pending.extra.is_empty() {
                String::new()
            } else {
                format!(" ({})", pending.extra)
            };
            Line::from(vec![
                Span::styled("Press ", theme::muted_style()),
                Span::styled(pending.key.label(), Style::default().fg(theme::primary())),
                Span::styled(format!(" again to quit{extra}"), theme::muted_style()),
            ])
        })
        .or_else(|| super::reverse_search::line(app, bar.width));
    let status_shown = status_line.is_some();
    if let Some(line) = status_line {
        if let Some(last) = rows.last_mut() {
            last.left = line.spans;
            last.icon = None;
            last.cwd = None;
            last.sessions = None;
            last.ctx_width = 0;
        }
    }
    let mut links = Vec::new();
    let mut footer_tokens_area = Rect::default();
    let mut footer_cwd_area = Rect::default();
    for (index, row) in rows.iter().enumerate() {
        if index as u16 >= bar.height {
            break;
        }
        let row_area = Rect {
            y: bar.y + index as u16,
            height: 1,
            ..bar
        };
        let left = Line::from(row.left.clone());
        let right = Line::from(row.right.clone());
        let left_width = (left.width() as u16).min(row_area.width);
        let right_width = right.width() as u16;
        let spaced = (row_area.x + left_width + 1).min(row_area.right());
        let right_x = row_area.right().saturating_sub(right_width).max(spaced);
        if let Some((from, to)) = row.cwd {
            let x = row_area.x + left.spans[..from].iter().map(Span::width).sum::<usize>() as u16;
            let width = left.spans[from..to].iter().map(Span::width).sum::<usize>() as u16;
            if width > 0 && x < row_area.right() {
                footer_cwd_area = Rect::new(x, row_area.y, width.min(row_area.right() - x), 1);
            }
        }
        // The row's links as span ranges, turned into screen areas once the row is laid out.
        let mut row_links = Vec::new();
        if row.kind == RowKind::Session {
            if let Some((from, to)) = row.sessions {
                if to > from {
                    row_links.push((from, to, BarLinkAction::OpenSessions, false));
                }
            }
            if let (Some((from, len)), Some(path)) = (
                row.icon,
                app.session.cwd.clone().map(crate::replay::footer_cwd),
            ) {
                // The icon flag widens the button over the blank cell fonts draw it on.
                row_links.push((from, from + len, BarLinkAction::CopyPath(path), true));
            }
        }
        links.extend(bottom_bar_parts::link_areas(&left, row_area, row_links));
        if row.kind == RowKind::Context && row.ctx_width > 0 {
            // The context gauge starts the row's left side; a click on it opens `/context`.
            footer_tokens_area = Rect {
                x: row_area.x,
                width: (row.ctx_width as u16).min(row_area.width),
                height: 1,
                ..row_area
            };
        }
        f.render_widget(
            Paragraph::new(left),
            Rect {
                width: left_width,
                ..row_area
            },
        );
        f.render_widget(
            Paragraph::new(right),
            Rect {
                x: right_x,
                width: row_area.right() - right_x,
                ..row_area
            },
        );
    }
    // The quit confirm or history search line takes the bar's slot: no links while it shows.
    if status_shown {
        links.clear();
    }
    app.view.bottom_bar_links = links;
    app.view.footer_cwd_area = footer_cwd_area;
    app.view.footer_tokens_area = footer_tokens_area;
    if app.view.mouse_position.is_some_and(|at| tokens_at(app, at)) {
        super::list_hover::paint_button(f.buffer_mut(), app.view.footer_tokens_area);
    }
    if let Some(chrome @ (Chrome::Cwd | Chrome::Context)) = nav::focused(app) {
        super::list_hover::paint_button(f.buffer_mut(), nav::area(app, chrome));
    }
    super::reverse_search::draw_caret(
        app,
        f,
        Rect {
            y: bar.y + bar.height.saturating_sub(1),
            height: 1,
            ..bar
        },
    );
    paint_selection(app, f, bar);
}

/// Whether `at` is on the footer's context gauge; a click there opens
/// `/context`, a side-channel read that also runs while a turn generates.
pub fn tokens_at(app: &App, at: (u16, u16)) -> bool {
    use crate::focus::Focus;
    // A rail window is no picker: the gauge stays clickable over it.
    let focus = app.focus();
    (focus.is_rail_surface() || matches!(focus, Focus::Composer | Focus::ContextApp))
        && !app.view.footer_tokens_area.is_empty()
        && app.view.footer_tokens_area.contains(at.into())
}

/// Whether a click at `at` acts on the footer (the context gauge or a painted link) instead of selecting text.
pub fn clickable_at(app: &App, at: (u16, u16)) -> bool {
    tokens_at(app, at) || link_at(app, at).is_some()
}

/// The painted link at `at` (the sessions button or the cwd's copy button), unless an overlay drawn over the footer blocks it.
pub fn link_at(app: &App, at: (u16, u16)) -> Option<&BarLink> {
    use crate::focus::Focus;
    if matches!(app.focus(), Focus::Config | Focus::ReleaseNotes) {
        return None;
    }
    app.view
        .bottom_bar_links
        .iter()
        .find(|link| link.area.contains(at.into()))
}

/// Highlight the bottom-bar selection and, on a pending release, copy its text.
fn paint_selection(app: &mut App, f: &mut Frame, area: Rect) {
    let Some((anchor, head, row_y)) = app
        .selection
        .bottom_bar
        .as_ref()
        .map(|sel| (sel.anchor, sel.head, sel.row))
    else {
        return;
    };
    let row = Rect {
        y: row_y.clamp(area.y, area.bottom().saturating_sub(1)),
        height: 1,
        ..area
    };
    let lo = anchor.min(head).max(row.x);
    let hi = anchor.max(head).min(row.right().saturating_sub(1));
    if lo > hi {
        app.selection.bottom_bar = None;
        return;
    }
    // The chain picks char/word/paragraph; snap the span the same way the
    // transcript does, once the painted row is known.
    let (x0, x1) = selected_columns(f.buffer_mut(), row, lo, hi, app.selection.granularity);
    // Cache the text every paint so a copy key can read it with autocopy off.
    let text = read_row(f.buffer_mut(), row.y, x0, x1);
    if let Some(sel) = app.selection.bottom_bar.as_mut() {
        sel.text = text;
    }
    honor_pending_copy(app);
    let style = Style::default()
        .fg(theme::selection_fg())
        .bg(theme::selection_bg());
    let buf = f.buffer_mut();
    for x in x0..=x1 {
        if let Some(cell) = buf.cell_mut((x, row.y)) {
            cell.set_style(cell.style().patch(style));
        }
    }
    app.view.copy_light.paint(buf, &[(row.y, x0, x1)]);
}

/// Copy a bottom-bar selection whose release armed a deferred copy, using the
/// text cached at paint time so no frame buffer is read. Called from paint and
/// before a new press supersedes the selection, so the copy is never dropped.
pub fn honor_pending_copy(app: &mut App) {
    let Some(sel) = app.selection.bottom_bar.as_ref() else {
        return;
    };
    if !sel.pending_copy {
        return;
    }
    let text = sel.text.clone();
    crate::ui::selection::autocopy(app, &text);
    if let Some(sel) = app.selection.bottom_bar.as_mut() {
        sel.pending_copy = false;
    }
}

/// Widen the raw column range `[lo, hi]` to the click granularity, reading the
/// painted row: a word snaps to its `\w+` run, a paragraph to the whole line.
pub fn selected_columns(
    buf: &Buffer,
    area: Rect,
    lo: u16,
    hi: u16,
    granularity: Granularity,
) -> (u16, u16) {
    let y = area.y;
    let right = area.right().saturating_sub(1);
    match granularity {
        Granularity::Char => (lo, hi),
        Granularity::Word => (
            cells::word_start(buf, lo, area.x, y),
            cells::word_end(buf, hi, right, y),
        ),
        Granularity::Paragraph => {
            let x0 = cells::skip_blanks_right(buf, area.x, right, y);
            (x0, cells::trim_blanks_left(buf, right, x0, y))
        }
    }
}

/// Read cells `[x0, x1]` on screen row `y` back as text, trimming trailing blanks.
fn read_row(buf: &Buffer, y: u16, x0: u16, x1: u16) -> String {
    let row: String = (x0..=x1)
        .filter_map(|x| buf.cell((x, y)).map(|cell| cell.symbol()))
        .collect();
    row.trim_end().to_string()
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::server::{GitStatusView, SessionStats};

    fn git() -> GitStatusView {
        GitStatusView {
            branch: Some("main".to_owned()),
            pull_request: Some(7),
            insertions: 12,
            deletions: 3,
            unstaged: true,
            ..Default::default()
        }
    }

    fn row_text(row: &BarRow) -> String {
        row.left.iter().map(|span| span.content.as_ref()).collect()
    }

    #[test]
    fn the_git_row_drops_segments_from_the_right_at_narrow_widths() {
        let full = git_row(&git(), 120).unwrap();
        let text = row_text(&full);
        assert!(text.contains("⎇ main"));
        assert!(text.contains("PR #7"));
        assert!(text.contains("(+12,-3)"));
        assert!(text.contains('*'));
        let narrow = git_row(&git(), 12).unwrap();
        let text = row_text(&narrow);
        assert!(text.contains("⎇ main"));
        assert!(!text.contains("PR #7"));
        assert!(!text.contains("(+12,-3)"));
    }

    #[test]
    fn rows_count_the_model_session_context_and_git_rows() {
        let mut app = App::default();
        app.session.startup_config.active_model = "mistral-medium-3.5[medium]".to_owned();
        app.session.tokens = (42_300, 600_000);
        app.session.stats = SessionStats {
            steps: 3,
            context_tokens: 42_300,
            session_prompt_tokens: 10_000,
            session_completion_tokens: 2_000,
            input_price_per_million: 3.0,
            output_price_per_million: 15.0,
            ..Default::default()
        };
        assert_eq!(rows(&app, 120).len(), 3);
        assert_eq!(height(&app, 120), 3);
        app.git_status = Some(git());
        let rows = rows(&app, 120);
        assert_eq!(rows.len(), 4);
        assert_eq!(height(&app, 120), 4);
        let context = rows
            .iter()
            .find(|row| row.kind == RowKind::Context)
            .unwrap();
        assert!(row_text(context).contains("cost $0.06"));
    }
}
