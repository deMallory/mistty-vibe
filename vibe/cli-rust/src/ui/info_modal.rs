//! The info modal paint: a centered box of wrapped lines over the base view
//! and the statusline menu, opened from the menu's `i` hint (MTY-1252).

use ratatui::layout::Rect;
use ratatui::Frame;

use super::{browser_box, hint_line};
use crate::app::App;
use crate::info_modal::{self, rows};
use crate::mouse::MouseTarget;

const TITLE: &str = "Info";
/// The modal's width, unless the screen is narrower.
const WIDTH: u16 = 64;
/// Below this screen width the modal does not fit and closes instead.
const MIN_WIDTH: u16 = 30;

/// The centered box: border, title row, blank, one row per line, hint row.
fn sizing(area: Rect, count: usize) -> Option<Rect> {
    let height = (count as u16 + 5).min(area.height);
    if area.width < MIN_WIDTH || height < 6 {
        return None;
    }
    let width = WIDTH.min(area.width);
    Some(Rect {
        x: area.x + (area.width - width) / 2,
        y: area.y + (area.height - height) / 2,
        width,
        height,
    })
}

/// Paint the open modal over `area`; a screen too small to hold it closes it,
/// so the flag never outlives the last painted frame.
pub fn draw(app: &mut App, f: &mut Frame, area: Rect) {
    if !app.info_modal.open {
        return;
    }
    let wrap = WIDTH.min(area.width).saturating_sub(4).max(1) as usize;
    let all = rows(app, wrap);
    let Some(box_area) = sizing(area, all.len()) else {
        app.info_modal.open = false;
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
    // The modal's rows are selectable text: registered after the Blocked box, so it wins.
    app.view.modal_text_area = Some(inner);
    crate::mouse::register_region(app, inner, MouseTarget::ModalText);
    let footer_y = inner.bottom().saturating_sub(1);
    let buf = f.buffer_mut();
    for (index, line) in all.iter().enumerate() {
        let y = inner.y + 2 + index as u16;
        if y >= footer_y {
            break;
        }
        buf.set_line(inner.x + 1, y, line, inner.width.saturating_sub(1));
    }
    hint_line::draw_footer(f, box_area, &info_modal::hints());
    crate::selection::modal::paint(app, f.buffer_mut(), inner);
}
