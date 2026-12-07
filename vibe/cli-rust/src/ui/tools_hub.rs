//! `/tools` modal: a centered frame over the base view, the module list or the
//! open module's text, the pantry panel, and the hint footer (vibe-tui-controls).

use ratatui::layout::{Constraint, Layout, Rect};
use ratatui::style::{Modifier, Style};
use ratatui::Frame;
use unicode_width::UnicodeWidthStr;

use super::{browser_box, hint_line, theme};
use crate::app::App;
use crate::hints::{action, key, Hint, CLOSE};
use crate::mouse::MouseTarget;
use crate::utils::text::{ellipsize, wrap_hard};

/// The modal's width, unless the screen is narrower.
const WIDTH: u16 = 100;
/// Below this screen width the modal does not fit and closes instead.
const MIN_WIDTH: u16 = 40;
/// Below this screen height the modal does not fit and closes instead.
const MIN_HEIGHT: u16 = 12;
/// The pantry's story list column width.
const SIDE_W: u16 = 28;

/// The centered box, or `None` when the screen cannot hold it.
fn sizing(area: Rect) -> Option<Rect> {
    let width = WIDTH.min(area.width);
    let height = area.height.saturating_sub(2);
    if area.width < MIN_WIDTH || height < MIN_HEIGHT {
        return None;
    }
    Some(Rect {
        x: area.x + (area.width - width) / 2,
        y: area.y + (area.height - height) / 2,
        width,
        height,
    })
}

/// The hints the mode allows, in the footer's order; `scrolls` says the open text overflows.
pub fn hints(app: &App, scrolls: bool) -> Vec<Hint> {
    let hub = &app.tools_hub;
    let mut hints: Vec<Hint> = Vec::new();
    if hub.detail_open {
        if crate::tools_hub::pantry_open(hub) {
            hints.push((key::ARROWS, "story"));
        } else if scrolls {
            hints.push((key::ARROWS, action::SCROLL));
        }
        hints.push((key::PAGE_UP_DOWN, "page"));
        hints.push(("←/tab", "list"));
    } else {
        if hub.modules.len() > 1 {
            hints.push((key::ARROWS, action::SELECT));
        }
        if !hub.modules.is_empty() {
            hints.push((key::ENTER, action::OPEN));
        }
    }
    if !hub.loading {
        hints.push(("r", action::REFRESH));
    }
    hints.push(CLOSE);
    hints
}

/// Paint the open modal over `area`; a screen too small to hold it closes it,
/// so the flag never outlives the last painted frame.
pub fn draw(app: &mut App, f: &mut Frame, area: Rect) {
    if !app.tools_hub.open {
        return;
    }
    let Some(box_area) = sizing(area) else {
        app.tools_hub.open = false;
        return;
    };
    crate::mouse::register_region(app, box_area, MouseTarget::Blocked);
    let inner = Rect {
        x: box_area.x + 1,
        y: box_area.y + 1,
        width: box_area.width.saturating_sub(2),
        height: box_area.height.saturating_sub(2),
    };
    let pantry = crate::tools_hub::pantry_open(&app.tools_hub);
    let rows = if pantry {
        Vec::new()
    } else {
        detail_rows(app, box_area)
    };
    // One provisional footer row to measure against, then the real hint set.
    // The frame's title takes the first inner row, so the content starts below it.
    let title_row = 1;
    let provisional = hint_line::extra(&hints(app, false), box_area.width) + 1;
    let answer_rows = u16::from(!app.tools_hub.answer.is_empty());
    let room = inner
        .height
        .saturating_sub(title_row + provisional + answer_rows) as usize;
    let scrolls = !pantry && rows.len() > room;
    let footer = hints(app, scrolls);
    let footer_rows = hint_line::extra(&footer, box_area.width) + 1;
    let room = inner
        .height
        .saturating_sub(title_row + footer_rows + answer_rows) as usize;
    let title = title(app, room, rows.len());
    browser_box::draw_frame(f, box_area, &title);
    let content = Rect {
        y: inner.y + title_row,
        height: room as u16,
        ..inner
    };
    if pantry {
        paint_pantry(app, f, content);
    } else if app.tools_hub.detail_open {
        paint_detail(app, f, content, &rows, room);
    } else {
        paint_list(app, f, content);
    }
    if !app.tools_hub.answer.is_empty() {
        let y = inner.bottom().saturating_sub(footer_rows + 1);
        f.buffer_mut().set_stringn(
            inner.x,
            y,
            &app.tools_hub.answer,
            inner.width as usize,
            theme::muted_style(),
        );
    }
    hint_line::draw_footer(f, box_area, &footer);
}

/// The open module's text wrapped to the frame; a wrapped row keeps its line's indent.
fn detail_rows(app: &App, rect: Rect) -> Vec<String> {
    let hub = &app.tools_hub;
    let Some(module) = hub.modules.get(hub.selected).filter(|_| hub.detail_open) else {
        return Vec::new();
    };
    let width = rect.width.saturating_sub(4) as usize;
    module
        .body
        .split('\n')
        .flat_map(|line| {
            let text = line.trim_start_matches(' ');
            let indent = line.len() - text.len();
            wrap_hard(text, width.saturating_sub(indent))
                .into_iter()
                .map(move |row| format!("{indent:width$}{row}", width = indent))
        })
        .collect()
}

/// `Tools`, then the open module, then the rows on show when some are hidden.
fn title(app: &mut App, room: usize, total: usize) -> String {
    let hub = &mut app.tools_hub;
    if crate::tools_hub::pantry_open(hub) {
        crate::tools_hub::ensure_stories(hub);
        let module = hub
            .modules
            .get(hub.selected)
            .map(|module| module.title.clone())
            .unwrap_or_default();
        let story = hub
            .stories
            .as_ref()
            .and_then(|stories| stories.get(hub.pantry_selected))
            .map(|story| story.name.clone())
            .unwrap_or_default();
        return format!("Tools · {module} · {story}");
    }
    hub.scroll = hub.scroll.min(total.saturating_sub(room));
    let Some(module) = hub.modules.get(hub.selected).filter(|_| hub.detail_open) else {
        return "Tools".to_owned();
    };
    if total <= room {
        return format!("Tools · {}", module.title);
    }
    let first = hub.scroll + 1;
    let last = (hub.scroll + room).min(total);
    format!("Tools · {} · {first}-{last} of {total}", module.title)
}

/// The selected row's style: the theme's selection pair.
fn selected_style() -> Style {
    Style::default()
        .fg(theme::selection_fg())
        .bg(theme::active().selection_bg)
}

fn paint_list(app: &App, f: &mut Frame, inner: Rect) {
    let hub = &app.tools_hub;
    let text = theme::text(theme::foreground());
    let buf = f.buffer_mut();
    if hub.modules.is_empty() {
        let note = if hub.loading {
            "Reading the tools."
        } else {
            "No tools to show."
        };
        let x = inner.x + inner.width.saturating_sub(note.width() as u16) / 2;
        buf.set_string(x, inner.y + 1, note, theme::muted_style());
        return;
    }
    let visible = inner.height as usize;
    let first = hub.selected.saturating_sub(visible.saturating_sub(1));
    let room = inner.width.saturating_sub(2) as usize;
    for (slot, (index, module)) in hub
        .modules
        .iter()
        .enumerate()
        .skip(first)
        .take(visible)
        .enumerate()
    {
        let y = inner.y + slot as u16;
        let chosen = index == hub.selected;
        let style = if chosen { selected_style() } else { text };
        if chosen {
            buf.set_style(
                Rect {
                    x: inner.x,
                    y,
                    width: inner.width,
                    height: 1,
                },
                style,
            );
        }
        let title = ellipsize(&module.title, room);
        let title_w = title.width();
        buf.set_string(inner.x + 1, y, title, style);
        let left = room.saturating_sub(title_w + 2);
        if left > 0 {
            buf.set_string(
                inner.x + 1 + title_w as u16 + 2,
                y,
                ellipsize(&module.summary, left),
                theme::muted_style(),
            );
        }
    }
}

/// A line that starts at the margin heads the indented lines under it.
fn paint_detail(app: &App, f: &mut Frame, inner: Rect, rows: &[String], room: usize) {
    let buf = f.buffer_mut();
    let plain = theme::text(theme::foreground());
    let bold = plain.add_modifier(Modifier::BOLD);
    for (slot, row) in rows
        .iter()
        .skip(app.tools_hub.scroll)
        .take(room)
        .enumerate()
    {
        let style = if row.starts_with(' ') { plain } else { bold };
        buf.set_string(inner.x + 1, inner.y + slot as u16, row, style);
    }
}

/// The pantry panel: the story list on one side, the selected story's preview on the other.
fn paint_pantry(app: &mut App, f: &mut Frame, inner: Rect) {
    crate::tools_hub::ensure_stories(&mut app.tools_hub);
    let hub = &app.tools_hub;
    let stories = hub.stories.as_deref().unwrap_or(&[]);
    let selected = hub.pantry_selected.min(stories.len().saturating_sub(1));
    let text = theme::text(theme::foreground());
    let buf = f.buffer_mut();
    let side_w = SIDE_W.min(inner.width.saturating_sub(8));
    let [side, pane] =
        Layout::horizontal([Constraint::Length(side_w), Constraint::Min(1)]).areas(inner);
    if stories.is_empty() {
        let note = "No stories to show.";
        let x = pane.x + pane.width.saturating_sub(note.width() as u16) / 2;
        buf.set_string(x, pane.y, note, theme::muted_style());
    }
    let visible = side.height as usize;
    let first = selected.saturating_sub(visible.saturating_sub(1));
    let room = side.width.saturating_sub(2) as usize;
    for (slot, (index, story)) in stories
        .iter()
        .enumerate()
        .skip(first)
        .take(visible)
        .enumerate()
    {
        let y = side.y + slot as u16;
        let chosen = index == selected;
        let style = if chosen { selected_style() } else { text };
        if chosen {
            buf.set_style(
                Rect {
                    x: side.x,
                    y,
                    width: side.width,
                    height: 1,
                },
                style,
            );
        }
        let label = format!("{:02} {} / {}", index + 1, story.group, story.name);
        buf.set_string(side.x + 1, y, ellipsize(&label, room), style);
    }
    let [head, body] = Layout::vertical([Constraint::Length(1), Constraint::Min(0)]).areas(pane);
    if let Some(story) = stories.get(selected) {
        let head_text = format!(" {} / {} ", story.group, story.name);
        buf.set_string(
            head.x,
            head.y,
            &head_text,
            theme::text(theme::foreground()).add_modifier(Modifier::BOLD),
        );
        let left = pane.width.saturating_sub(head_text.width() as u16) as usize;
        if left > 0 {
            buf.set_string(
                head.x + head_text.width() as u16,
                head.y,
                ellipsize(&story.description, left),
                theme::muted_style(),
            );
        }
        story.render(body, buf);
    }
}
