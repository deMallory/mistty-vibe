//! The footer cwd is one button that copies the whole path; once shortened, a copy icon ends it.

use crossterm::event::{MouseButton, MouseEventKind};
use tokio::sync::mpsc;

use vibe_rs::app::{App, Status};
use vibe_rs::pointer::{self, Shape};
use vibe_rs::telemetry::{self, event, TelemetryEvent};
use vibe_rs::ui::bottom_bar::{self, BarLinkAction};

use crate::support::{bottom_bar, bottom_bar_row, click, column, mouse, send_mouse};

const CWD: &str = "~/work/dashboard/vibe/cli-rust";
const WIDTH: u16 = 30;

/// A narrow footer that shortens the cwd, and the column of its copy icon.
fn footer() -> (App, u16) {
    let mut app = App::default();
    app.set_status(Status::Ready);
    app.session.cwd = Some(CWD.into());
    app.session.tokens = (0, 600_000);
    let row = bottom_bar_row(&mut app, WIDTH);
    assert!(row.starts_with("MISTTy · …/vibe/cli-rust ⧉"), "{row:?}");
    let icon = column(&row, "⧉");
    (app, icon)
}

/// The text lengths of the `user_copied_text` events recorded so far.
fn copied_lengths(rx: &mut mpsc::Receiver<TelemetryEvent>) -> Vec<u64> {
    std::iter::from_fn(|| rx.try_recv().ok())
        .filter(|event| event.name == event::USER_COPIED_TEXT)
        .filter_map(|event| event.properties["text_length"].as_u64())
        .collect()
}

#[test]
fn a_click_on_the_icon_copies_the_whole_cwd() {
    let (mut app, icon) = footer();
    let (tx, mut rx) = mpsc::channel(telemetry::TELEMETRY_CHANNEL_CAP);
    app.telemetry_tx = Some(tx);

    click(&mut app, icon, 0);

    let notice = app.overlays.notice.as_ref().expect("copy notice");
    assert!(notice.text.starts_with("Copied"), "{:?}", notice.text);
    assert_eq!(copied_lengths(&mut rx), [CWD.chars().count() as u64]);
    assert!(app.selection.bottom_bar.is_none(), "no selection is armed");
}

#[test]
fn a_press_and_release_across_the_icon_halves_copies_the_whole_cwd() {
    let (mut app, icon) = footer();
    let (tx, mut rx) = mpsc::channel(telemetry::TELEMETRY_CHANNEL_CAP);
    app.telemetry_tx = Some(tx);

    send_mouse(
        &mut app,
        mouse(MouseEventKind::Down(MouseButton::Left), icon, 0),
    );
    send_mouse(
        &mut app,
        mouse(MouseEventKind::Drag(MouseButton::Left), icon + 1, 0),
    );
    send_mouse(
        &mut app,
        mouse(MouseEventKind::Up(MouseButton::Left), icon + 1, 0),
    );

    assert_eq!(copied_lengths(&mut rx), [CWD.chars().count() as u64]);
    assert!(app.selection.bottom_bar.is_none(), "no selection is armed");
}

#[test]
fn a_double_click_on_the_icon_copies_the_path_twice_and_selects_nothing() {
    let (mut app, icon) = footer();
    let (tx, mut rx) = mpsc::channel(telemetry::TELEMETRY_CHANNEL_CAP);
    app.telemetry_tx = Some(tx);
    let length = CWD.chars().count() as u64;

    click(&mut app, icon, 0);
    bottom_bar_row(&mut app, WIDTH);
    click(&mut app, icon, 0);

    assert_eq!(copied_lengths(&mut rx), [length, length]);
    assert!(
        app.selection.bottom_bar.is_none(),
        "no word is armed to copy"
    );
}

#[test]
fn a_bare_click_on_the_path_text_toggles_the_status_menu_without_copying() {
    let (mut app, _) = footer();
    let (tx, mut rx) = mpsc::channel(telemetry::TELEMETRY_CHANNEL_CAP);
    app.telemetry_tx = Some(tx);
    // The fork's copy link is the icon only; the cwd text is a bare bar cell.
    let row = bottom_bar_row(&mut app, WIDTH);
    let path = column(&row, "…/vibe/cli-rust");
    assert!(bottom_bar::link_at(&app, (path, 0)).is_none());

    click(&mut app, path + 1, 0);

    assert!(copied_lengths(&mut rx).is_empty(), "the text is no copy button");
    assert!(
        app.status_menu.open,
        "a bare click on the bar opens the statusline menu"
    );
}

#[test]
fn the_icon_and_the_cell_its_glyph_overflows_are_the_hit_area_and_carry_the_whole_path() {
    let (app, icon) = footer();

    let link = bottom_bar::link_at(&app, (icon, 0)).expect("icon link");
    assert!(matches!(&link.action, BarLinkAction::CopyPath(path) if path == CWD));
    assert_eq!((link.area.x, link.area.width), (icon, 2));
    assert!(
        bottom_bar::link_at(&app, (icon - 2, 0)).is_none(),
        "the cwd text is no link: the copy button is the icon only"
    );
    assert!(
        bottom_bar::link_at(&app, (icon + 1, 0)).is_some(),
        "the icon's right half"
    );
    assert!(bottom_bar::link_at(&app, (icon + 2, 0)).is_none());
}

#[test]
fn a_click_on_the_right_half_of_the_icon_copies_the_whole_cwd() {
    let (mut app, icon) = footer();
    let (tx, mut rx) = mpsc::channel(telemetry::TELEMETRY_CHANNEL_CAP);
    app.telemetry_tx = Some(tx);

    click(&mut app, icon + 1, 0);

    assert_eq!(copied_lengths(&mut rx), [CWD.chars().count() as u64]);
    assert!(app.selection.bottom_bar.is_none(), "no selection is armed");
}

#[test]
fn hovering_the_icon_or_its_overflow_cell_shows_the_hand_and_hovers_the_button() {
    let (mut app, icon) = footer();
    bottom_bar(&mut app, WIDTH);

    for x in [icon, icon + 1] {
        send_mouse(&mut app, mouse(MouseEventKind::Moved, x, 0));

        assert_eq!(pointer::shape(&mut app), Shape::Pointer, "column {x}");
        let hovered = vibe_rs::hover::at(&mut app, (x, 0)).expect("hover");
        assert_eq!(hovered.look, vibe_rs::hover::Look::Button);
        assert_eq!(
            (hovered.rows[0].x, hovered.rows[0].width),
            (icon, 2),
            "column {x}"
        );
    }

    // The cwd text is no button in the fork: no hand over it.
    send_mouse(&mut app, mouse(MouseEventKind::Moved, icon - 3, 0));
    assert_eq!(pointer::shape(&mut app), Shape::Default, "the path text");
    assert!(vibe_rs::hover::at(&mut app, (icon - 3, 0)).is_none());
}

#[test]
fn a_drag_from_beside_the_button_onto_the_path_selects_instead_of_copying_it() {
    let (mut app, icon) = footer();
    let (tx, mut rx) = mpsc::channel(telemetry::TELEMETRY_CHANNEL_CAP);
    app.telemetry_tx = Some(tx);

    send_mouse(
        &mut app,
        mouse(MouseEventKind::Down(MouseButton::Left), icon + 2, 0),
    );
    send_mouse(
        &mut app,
        mouse(MouseEventKind::Drag(MouseButton::Left), 2, 0),
    );
    send_mouse(&mut app, mouse(MouseEventKind::Up(MouseButton::Left), 2, 0));

    assert!(copied_lengths(&mut rx).is_empty());
    assert!(
        app.selection.bottom_bar.is_some(),
        "the drag keeps its selection"
    );
}

#[test]
fn the_icon_is_inert_under_an_overlay_drawn_over_the_footer() {
    let (mut app, icon) = footer();
    app.config_screen.open = true;

    assert!(bottom_bar::link_at(&app, (icon, 0)).is_none());
}

#[test]
fn a_cwd_shown_in_full_has_no_icon_and_no_copy_link() {
    let mut app = App::default();
    app.session.cwd = Some(CWD.into());
    app.session.tokens = (0, 600_000);

    let row = bottom_bar_row(&mut app, 120);

    assert!(
        row.starts_with(&format!("MISTTy · ← sessions · {CWD} ")),
        "{row:?}"
    );
    assert!(!row.contains('⧉'));
    let links = &app.view.bottom_bar_links;
    assert!(
        links
            .iter()
            .all(|link| !matches!(link.action, BarLinkAction::CopyPath(_))),
        "the copy link is the icon only: a cwd shown in full has none"
    );
}

#[test]
fn at_every_width_the_icon_shows_exactly_when_the_cwd_is_shortened_and_stays_in_the_row() {
    let mut app = App::default();
    app.session.cwd = Some(CWD.into());
    app.session.tokens = (0, 600_000);

    for width in 1..=60 {
        let row = bottom_bar_row(&mut app, width);
        let links = &app.view.bottom_bar_links;
        assert!(
            links.iter().all(|link| link.area.right() <= width),
            "{width}: {row:?}"
        );
        // The sessions hint is a link too; the icon shows exactly when the copy link exists.
        let copy_link = links
            .iter()
            .any(|link| matches!(link.action, BarLinkAction::CopyPath(_)));
        assert_eq!(row.contains('⧉'), copy_link, "{width}: {row:?}");
    }
}

#[test]
fn without_a_cwd_there_is_no_icon() {
    let mut app = App::default();
    app.session.tokens = (0, 600_000);

    let row = bottom_bar_row(&mut app, WIDTH);

    assert!(row.starts_with("MISTTy · -"), "{row:?}");
    assert!(!row.contains('⧉'));
    assert!(app.view.bottom_bar_links.is_empty());
}

#[test]
fn in_navigation_mode_a_focused_cwd_shown_in_full_keeps_its_focus_paint_under_the_mouse() {
    use crossterm::event::KeyCode;
    use ratatui::style::Modifier;
    use vibe_rs::rail::nav::{self, Chrome};

    let mut app = crate::navigation_mode::ready(App::default());
    crate::support::send_key(&mut app, crate::support::ctrl('x'));
    // Ctrl+X lands on the composer title's model; one Down reaches the footer's cwd row.
    crate::support::press(&mut app, KeyCode::Down);
    assert_eq!(nav::focused(&app), Some(Chrome::Cwd));
    let buffer = crate::support::redraw(&mut app);
    // The bar stacks several rows; the cwd sits on the session row, above the gauges.
    let bar = bottom_bar::height(&app, buffer.area.width);
    let y = app.view.footer_cwd_area.y;
    assert!(y >= buffer.area.height - bar, "the cwd row is inside the bar");
    let row = crate::support::row(&buffer, y);
    assert!(!row.contains('⧉'), "{row:?}");
    let x = column(&row, "/tmp/project");

    // The focus paint covers the cwd text in the buffer; the text itself is no click target.
    assert!(
        buffer[(x + 1, y)].modifier.contains(Modifier::BOLD),
        "the focus paint keeps the text"
    );
    assert!(vibe_rs::hover::at(&mut app, (x + 1, y)).is_none());
    app.view.mouse_position = Some((x + 1, y));
    assert_eq!(pointer::shape(&mut app), Shape::Default);
}

#[test]
fn in_navigation_mode_the_focused_cwd_keeps_its_focus_paint_and_only_its_icon_takes_the_hover() {
    use crossterm::event::KeyCode;
    use vibe_rs::rail::nav::{self, Chrome};

    let mut app = crate::navigation_mode::ready(App::default());
    let long = format!("/tmp/{}", "deep/".repeat(20));
    app.session.cwd = Some(long.trim_end_matches('/').into());
    crate::support::send_key(&mut app, crate::support::ctrl('x'));
    // Ctrl+X lands on the composer title's model; one Down reaches the footer's cwd row.
    crate::support::press(&mut app, KeyCode::Down);
    assert_eq!(nav::focused(&app), Some(Chrome::Cwd));
    let buffer = crate::support::redraw(&mut app);
    // The bar stacks several rows; the cwd sits on the session row, above the gauges.
    let bar = bottom_bar::height(&app, buffer.area.width);
    let text = app.view.footer_cwd_area;
    let y = text.y;
    assert!(y >= buffer.area.height - bar, "the cwd row is inside the bar");
    let row = crate::support::row(&buffer, y);
    let icon = column(&row, "⧉");

    // Only the copy icon takes the button hover; the focus paint keeps the text.
    for x in [icon, icon + 1] {
        let hovered = vibe_rs::hover::at(&mut app, (x, y)).expect("hover");
        assert_eq!(hovered.look, vibe_rs::hover::Look::Button, "column {x}");
        assert_eq!(hovered.rows.len(), 1, "column {x}");
        let rows = hovered.rows[0];
        assert_eq!((rows.x, rows.width), (icon, 2), "the icon takes the hover");
        app.view.mouse_position = Some((x, y));
        assert_eq!(pointer::shape(&mut app), Shape::Pointer);
    }
    assert!(vibe_rs::hover::at(&mut app, (text.right() - 1, y)).is_none());
}
