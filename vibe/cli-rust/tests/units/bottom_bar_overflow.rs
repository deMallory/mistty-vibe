//! Regression: a long cwd clipped the bottom bar; its row now keeps the cwd's
//! end and the copy icon while the context gauge keeps its own row.

use vibe_rs::app::App;

use crate::support::bottom_bar_rows;

const WIDTH: u16 = 120;

#[test]
fn a_long_cwd_keeps_its_end_and_the_context_gauge_keeps_its_row() {
    let cwd = format!("/tmp/{}", "x".repeat(110));
    let mut app = App::default();
    app.session.cwd = Some(cwd);
    app.session.tokens = (0, 600_000);

    let rows = bottom_bar_rows(&mut app, WIDTH);

    let session = rows[0].trim_end();
    assert!(
        session.starts_with("MISTTy · ← sessions · …"),
        "{session:?}"
    );
    assert!(session.ends_with("⧉"), "{session:?}");
    assert_eq!(session.chars().count(), WIDTH as usize, "{session:?}");
    assert!(
        rows[1].trim_end().ends_with("ctx        0/600k"),
        "{:?}",
        rows[1]
    );
}

#[test]
fn a_short_cwd_is_left_untouched() {
    let mut app = App::default();
    app.session.cwd = Some("/tmp/project".into());
    app.session.tokens = (0, 600_000);

    let rows = bottom_bar_rows(&mut app, WIDTH);

    assert!(
        rows[0].starts_with("MISTTy · ← sessions · /tmp/project "),
        "{:?}",
        rows[0]
    );
    assert!(
        rows[1].trim_end().ends_with("ctx        0/600k"),
        "{:?}",
        rows[1]
    );
}
