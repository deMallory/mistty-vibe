//! Hovering a question option row tints it with the faint hover background,
//! unless the row is the highlighted one.

use vibe_rs::ui::theme;

use crate::support::{redraw, with_question};

#[test]
fn the_hovered_question_option_takes_the_hover_background() {
    let mut app = with_question(false);
    redraw(&mut app);
    let row = app.question_app.list.rows_of(1).next().unwrap();
    let base = redraw(&mut app)[(row.x, row.y)].bg;
    app.view.mouse_position = Some((row.x + 2, row.y));

    let buffer = redraw(&mut app);
    assert_ne!(theme::block_hover_bg(base), base);
    assert_eq!(buffer[(row.x, row.y)].bg, theme::block_hover_bg(base));
}

#[test]
fn the_highlighted_question_option_keeps_its_bar_under_the_mouse() {
    let mut app = with_question(false);
    redraw(&mut app);
    let row = app
        .question_app
        .list
        .rows_of(app.question_app.list.selected())
        .next()
        .unwrap();
    let bar = redraw(&mut app)[(row.x, row.y)].bg;
    app.view.mouse_position = Some((row.x + 2, row.y));

    assert_eq!(redraw(&mut app)[(row.x, row.y)].bg, bar);
}
