//! The command palette modal: a centered box with the search row, the filtered
//! command and skill rows and the key-hint footer (MTY-1252).

use ratatui::layout::Rect;
use ratatui::style::{Modifier, Style};
use ratatui::Frame;
use unicode_width::UnicodeWidthStr;

use super::{browser_box, hint_line, list_cursor, theme};
use crate::app::App;
use crate::command_palette::{self, Item};
use crate::mouse::MouseTarget;

const TITLE: &str = "Command Palette";
/// The prompt glyph in front of the query while the field is focused.
const SEARCH_PROMPT: &str = "> ";

/// The centered modal: half the screen wide, 44 to 80 columns, capped height.
/// Below 44 columns it takes the whole width.
fn sizing(area: Rect) -> Option<Rect> {
    if area.width < 24 || area.height < 12 {
        return None;
    }
    // Not `clamp`: it panics when the 44 floor exceeds a narrow screen.
    let width = (area.width / 2).max(44).min(area.width.min(80));
    let height = (area.height - 4).min(28);
    if height < 8 {
        return None;
    }
    Some(Rect {
        x: area.x + (area.width - width) / 2,
        y: area.y + (area.height - height) / 2,
        width,
        height,
    })
}

pub fn draw(app: &mut App, f: &mut Frame, area: Rect) {
    let Some(box_area) = sizing(area) else {
        return;
    };
    crate::mouse::register_region(app, box_area, MouseTarget::Blocked);
    browser_box::draw_frame(f, box_area, TITLE);
    let inner = Rect {
        x: box_area.x + 1,
        y: box_area.y + 1,
        width: box_area.width.saturating_sub(2),
        height: box_area.height.saturating_sub(2),
    };
    if inner.height < 6 {
        return;
    }
    let search_row = Rect {
        y: inner.y + 1,
        height: 1,
        ..inner
    };
    let list = Rect {
        y: inner.y + 3,
        height: inner.height.saturating_sub(4),
        ..inner
    };
    draw_search(f, search_row, &app.command_palette.search);
    draw_list(f, list, app);
    hint_line::draw_footer(f, box_area, &command_palette::hints(app));
}

/// The search row: `> ` then the query, with a block caret on the next cell.
fn draw_search(f: &mut Frame, area: Rect, search: &crate::search_field::Search) {
    let buf = f.buffer_mut();
    let muted = theme::muted_style().bg(theme::background());
    let prompt = if search.focused { SEARCH_PROMPT } else { "  " };
    buf.set_stringn(area.x, area.y, prompt, area.width as usize, muted);
    let x = area.x + prompt.width() as u16;
    let room = area.width.saturating_sub(prompt.width() as u16);
    let shown = (search.query.width() as u16).min(room.saturating_sub(1));
    let text = Style::default()
        .fg(theme::foreground())
        .bg(theme::background());
    buf.set_stringn(x, area.y, &search.query, shown as usize, text);
    if search.focused {
        let caret = x + shown;
        if let Some(cell) = buf.cell_mut((caret, area.y)) {
            cell.set_style(list_cursor::caret());
        }
    }
}

/// The filtered rows; the viewport follows the cursor.
fn draw_list(f: &mut Frame, area: Rect, app: &App) {
    let items = command_palette::visible(app);
    let selected = app.command_palette.selected;
    let rows = area.height as usize;
    if rows == 0 {
        return;
    }
    let first = if selected >= rows {
        selected + 1 - rows
    } else {
        0
    };
    let buf = f.buffer_mut();
    for (offset, index) in (first..items.len()).enumerate() {
        if offset >= rows {
            break;
        }
        let y = area.y + offset as u16;
        let highlighted = index == selected;
        if highlighted {
            buf.set_style(
                Rect {
                    y,
                    height: 1,
                    ..area
                },
                list_cursor::style(),
            );
        }
        let (text, dim) = list_cursor::styles(highlighted);
        match &items[index] {
            Item::Header(title) => {
                buf.set_stringn(
                    area.x + 1,
                    y,
                    *title,
                    area.width.saturating_sub(2) as usize,
                    theme::muted_style()
                        .bg(theme::background())
                        .add_modifier(Modifier::BOLD),
                );
            }
            Item::Row { label, description } => {
                let label_x = area.x + 1;
                buf.set_stringn(
                    label_x,
                    y,
                    label,
                    area.width.saturating_sub(2) as usize,
                    text,
                );
                if !description.is_empty() {
                    // Right-aligned when it fits, else after the label, clipped.
                    let desc_width = description.width() as u16;
                    let desc_x = if desc_width + 1 < area.right().saturating_sub(label_x) {
                        area.right().saturating_sub(desc_width + 1)
                    } else {
                        label_x + label.width() as u16 + 2
                    };
                    buf.set_stringn(
                        desc_x,
                        y,
                        description,
                        area.right().saturating_sub(desc_x) as usize,
                        dim,
                    );
                }
            }
        }
    }
}
