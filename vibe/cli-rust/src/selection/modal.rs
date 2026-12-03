//! Modal text selection: a multi-row screen range copied on release.

use ratatui::buffer::Buffer;
use ratatui::layout::Rect;
use ratatui::style::Style;

use crate::app::{App, Surface};
use crate::selection::{Granularity, Release};
use crate::ui::theme;

/// A multi-row selection in a modal's text area (anchor/head are screen cells).
#[derive(Clone)]
pub struct ModalSelection {
    pub anchor: (u16, u16),
    pub head: (u16, u16),
    /// Set on release: the next paint extracts the text and copies it.
    pub pending_copy: bool,
    /// Selected text cached at paint time so the copy reads no frame buffer.
    pub text: String,
}

/// Start a modal selection at screen cell `at`, feeding the shared click chain.
pub fn press(app: &mut App, at: (u16, u16)) {
    app.selection.region = None;
    app.selection.bottom_bar = None;
    app.chat_input.anchor = None;
    app.selection.composer_anchor = None;
    app.selection.press = Some(at);
    app.selection.dragged = false;
    app.selection.granularity = app.selection.chain.press(at, crate::clock::now());
    app.selection.drag = Some(Surface::ModalText);
    app.selection.modal = Some(ModalSelection {
        anchor: at,
        head: at,
        pending_copy: false,
        text: String::new(),
    });
}

/// Extend the selection to screen cell `at`.
pub fn drag(app: &mut App, at: (u16, u16)) {
    if app.selection.press.is_some_and(|press| press != at) {
        app.selection.dragged = true;
    }
    if let Some(sel) = app.selection.modal.as_mut() {
        sel.head = at;
    }
}

/// End the gesture: a moved pointer or a word/row click arms the deferred copy.
pub fn release(app: &mut App) -> Release {
    match app.selection.modal.as_mut() {
        Some(sel) if sel.anchor != sel.head || app.selection.granularity != Granularity::Char => {
            sel.pending_copy = true;
            Release::Selected
        }
        _ => {
            app.selection.modal = None;
            Release::Nothing
        }
    }
}

/// Highlight the selection clamped to `area`, cache its text, honor the copy.
pub fn paint(app: &mut App, buf: &mut Buffer, area: Rect) {
    let Some(sel) = app.selection.modal.clone() else {
        return;
    };
    let x0 = sel.anchor.0.min(sel.head.0).max(area.x);
    let x1 = sel
        .anchor
        .0
        .max(sel.head.0)
        .min(area.right().saturating_sub(1));
    let y0 = sel.anchor.1.min(sel.head.1).max(area.y);
    let y1 = sel
        .anchor
        .1
        .max(sel.head.1)
        .min(area.bottom().saturating_sub(1));
    if x0 > x1 || y0 > y1 {
        return;
    }
    let rows: Vec<String> = (y0..=y1)
        .map(|y| {
            let row: String = (x0..=x1)
                .filter_map(|x| buf.cell((x, y)).map(|cell| cell.symbol()))
                .collect();
            row.trim_end().to_string()
        })
        .collect();
    if let Some(sel) = app.selection.modal.as_mut() {
        sel.text = rows.join("\n");
    }
    honor_pending_copy(app);
    let style = Style::default()
        .fg(theme::selection_fg())
        .bg(theme::selection_bg());
    for y in y0..=y1 {
        for x in x0..=x1 {
            if let Some(cell) = buf.cell_mut((x, y)) {
                cell.set_style(cell.style().patch(style));
            }
        }
    }
}

/// Copy a modal selection whose release armed a deferred copy.
pub fn honor_pending_copy(app: &mut App) {
    let Some(sel) = app.selection.modal.as_ref() else {
        return;
    };
    if !sel.pending_copy {
        return;
    }
    let text = sel.text.clone();
    crate::ui::notice::copy_if_autocopy(app, &text);
    if let Some(sel) = app.selection.modal.as_mut() {
        sel.pending_copy = false;
    }
}
