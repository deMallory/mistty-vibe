//! Modal text selection: a drag over a modal's rows copies them on release (MTY-1252).

use crossterm::event::MouseEventKind;
use ratatui::buffer::Buffer;
use ratatui::layout::Rect;

use vibe_rs::app::App;
use vibe_rs::{info_modal, status_menu};

use crate::support::{down, drag, redraw, row, send_mouse, up};

/// The cell of `needle` inside the modal's painted area.
fn cell_in(buffer: &Buffer, area: Rect, needle: &str) -> (u16, u16) {
    (area.y..area.bottom())
        .find_map(|y| {
            let line = row(buffer, y);
            line.find(needle).map(|at| {
                let column = line[..at].chars().count() as u16;
                (column, y)
            })
        })
        .expect("painted needle")
}

/// The cell just past `word`, which starts at `at`.
fn past(at: (u16, u16), word: &str) -> (u16, u16) {
    (at.0 + word.chars().count() as u16, at.1)
}

fn menu_app() -> App {
    let mut app = App::default();
    app.model_picker.current_model = "devstral-small".to_owned();
    app.session.cwd = Some("/opt/proj".to_owned());
    app.session.session_id = Some("abc123".to_owned());
    status_menu::open(&mut app);
    app
}

fn drag_cells(app: &mut App, start: (u16, u16), end: (u16, u16)) {
    send_mouse(app, down(start.0, start.1));
    send_mouse(app, drag(end.0, end.1));
    send_mouse(app, up(end.0, end.1));
}

#[test]
fn a_drag_over_menu_rows_selects_and_copies_them_on_release() {
    let mut app = menu_app();
    let buffer = redraw(&mut app);
    let area = app.view.modal_text_area.expect("modal area");
    let start = cell_in(&buffer, area, "model");
    let pid = cell_in(&buffer, area, "pid");
    // Past the end of "model", the rightmost expected word, so the rectangle spans both labels.
    let end = (past(start, "model").0, pid.1);

    drag_cells(&mut app, start, end);
    redraw(&mut app);

    let sel = app.selection.modal.as_ref().expect("modal selection");
    assert!(sel.text.contains("model"));
    assert!(sel.text.contains("pid"));
    assert!(!sel.pending_copy);
    let notice = app.overlays.notice.as_ref().expect("copied notice");
    assert!(notice.text.starts_with("Copied"));
}

#[test]
fn a_plain_click_in_the_menu_selects_nothing() {
    let mut app = menu_app();
    let buffer = redraw(&mut app);
    let area = app.view.modal_text_area.expect("modal area");
    let at = cell_in(&buffer, area, "model");

    drag_cells(&mut app, at, at);
    redraw(&mut app);

    assert!(app.selection.modal.is_none());
    assert!(app.overlays.notice.is_none());
}

#[test]
fn with_autocopy_off_the_release_caches_the_text_without_copying() {
    let mut app = menu_app();
    app.session.startup_config.autocopy_to_clipboard = false;
    let buffer = redraw(&mut app);
    let area = app.view.modal_text_area.expect("modal area");
    let start = cell_in(&buffer, area, "model");
    // Past the end of "pid", the last expected word, so the rectangle spans it.
    let end = past(cell_in(&buffer, area, "pid"), "pid");

    drag_cells(&mut app, start, end);
    redraw(&mut app);

    let sel = app.selection.modal.as_ref().expect("modal selection");
    assert!(sel.text.contains("pid"));
    assert!(!sel.pending_copy);
    assert!(app.overlays.notice.is_none());
}

#[test]
fn a_double_click_arms_the_copy_like_a_drag_does() {
    let mut app = menu_app();
    let buffer = redraw(&mut app);
    let area = app.view.modal_text_area.expect("modal area");
    let at = cell_in(&buffer, area, "model");

    send_mouse(&mut app, down(at.0, at.1));
    send_mouse(&mut app, up(at.0, at.1));
    send_mouse(&mut app, down(at.0, at.1));
    send_mouse(&mut app, up(at.0, at.1));
    redraw(&mut app);

    let sel = app.selection.modal.as_ref().expect("modal selection");
    assert!(!sel.pending_copy);
    let notice = app.overlays.notice.as_ref().expect("copied notice");
    assert!(notice.text.starts_with("Copied"));
}

#[test]
fn a_drag_past_the_box_edge_clamps_to_the_modal_area() {
    let mut app = menu_app();
    let buffer = redraw(&mut app);
    let area = app.view.modal_text_area.expect("modal area");
    let start = cell_in(&buffer, area, "model");

    drag_cells(&mut app, start, (0, 0));
    redraw(&mut app);

    let sel = app.selection.modal.as_ref().expect("modal selection");
    assert_eq!(sel.anchor, start);
    assert_eq!(sel.head, (area.x, area.y));
}

#[test]
fn a_drag_over_info_modal_rows_copies_them_on_release() {
    let mut app = App::default();
    info_modal::open(&mut app);
    redraw(&mut app);
    let area = app.view.modal_text_area.expect("modal area");
    let start = (area.x + 1, area.y + 2);
    let end = (area.x + 10, area.bottom().saturating_sub(2));

    drag_cells(&mut app, start, end);
    redraw(&mut app);

    let sel = app.selection.modal.as_ref().expect("modal selection");
    assert!(sel.text.lines().count() >= 2);
    let notice = app.overlays.notice.as_ref().expect("copied notice");
    assert!(notice.text.starts_with("Copied"));
}

#[test]
fn a_lost_release_still_copies_the_modal_selection() {
    let mut app = menu_app();
    let buffer = redraw(&mut app);
    let area = app.view.modal_text_area.expect("modal area");
    let start = cell_in(&buffer, area, "model");
    // Past the end of "pid", the last expected word, so the rectangle spans it.
    let end = past(cell_in(&buffer, area, "pid"), "pid");
    send_mouse(&mut app, down(start.0, start.1));
    send_mouse(&mut app, drag(end.0, end.1));

    // A pointer move without a button ends the drag: it copies what it selected.
    send_mouse(&mut app, crate::support::mouse(MouseEventKind::Moved, 0, 0));
    redraw(&mut app);

    let sel = app.selection.modal.as_ref().expect("modal selection");
    assert!(sel.text.contains("pid"));
    let notice = app.overlays.notice.as_ref().expect("copied notice");
    assert!(notice.text.starts_with("Copied"));
}
