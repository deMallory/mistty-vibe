//! The statusline menu modal: a centered box of label/value rows and the
//! key-hint footer over the base view.

use ratatui::layout::Rect;
use ratatui::Frame;

use super::{browser_box, hint_line, theme};
use crate::app::App;
use crate::mouse::MouseTarget;
use crate::status_menu::{self, rows};
use crate::utils::text::ellipsize;

const TITLE: &str = "Status";
/// The label column: the widest label plus the gap before the value.
const LABEL_COL: u16 = 10;
/// The menu's width, unless the screen is narrower.
const WIDTH: u16 = 52;
/// Below this screen width the menu does not fit and closes instead.
const MIN_WIDTH: u16 = 30;

/// The centered box: border, title row, blank, one row per datum, hint row.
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

/// Paint the open menu over `area`; a screen too small to hold it closes it,
/// so the flag never outlives the last painted frame.
pub fn draw(app: &mut App, f: &mut Frame, area: Rect) {
    if !app.status_menu.open {
        return;
    }
    let all = rows(app);
    let Some(box_area) = sizing(area, all.len()) else {
        app.status_menu.open = false;
        return;
    };
    crate::mouse::register_region(app, box_area, MouseTarget::Blocked);
    // The menu's text is selectable: registered after the Blocked box, before the hint, so both win.
    app.view.modal_text_area = Some(box_area);
    crate::mouse::register_region(app, box_area, MouseTarget::ModalText);
    browser_box::draw_frame(f, box_area, TITLE);
    let inner = Rect {
        x: box_area.x + 1,
        y: box_area.y + 1,
        width: box_area.width.saturating_sub(2),
        height: box_area.height.saturating_sub(2),
    };
    let footer_y = inner.bottom().saturating_sub(1);
    let room = inner.width.saturating_sub(1 + LABEL_COL) as usize;
    let label = theme::muted_style();
    let value = theme::text(theme::foreground());
    let buf = f.buffer_mut();
    for (index, (name, text)) in all.iter().enumerate() {
        let y = inner.y + 2 + index as u16;
        if y >= footer_y {
            break;
        }
        let x = inner.x + 1;
        buf.set_stringn(x, y, *name, LABEL_COL as usize, label);
        buf.set_stringn(x + LABEL_COL, y, ellipsize(text, room), room, value);
    }
    hint_line::draw_footer(f, box_area, &status_menu::hints());
    // The `i open` hint is clickable: registered after the Blocked box, so it wins.
    let hint_area = Rect {
        x: box_area.x + 2,
        y: box_area.bottom().saturating_sub(2),
        width: crate::hints::width(&[status_menu::INFO_HINT])
            .min(box_area.width.saturating_sub(4)),
        height: 1,
    };
    crate::mouse::register_region(app, hint_area, MouseTarget::StatusMenuInfo);
    crate::selection::modal::paint(app, f.buffer_mut(), box_area);
}
