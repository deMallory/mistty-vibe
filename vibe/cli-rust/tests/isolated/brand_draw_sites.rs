//! The two brand draw sites stay in the palette: the banner wordmark takes the
//! theme ink and the prompt marker takes the input caret colour on the al
//! themes, while upstream themes keep the fixed brand orange (MTY-1194).

use ratatui::backend::TestBackend;
use ratatui::layout::Rect;
use ratatui::style::Color;
use ratatui::Terminal;
use serde_json::json;
use vibe_rs::app::App;
use vibe_rs::ui::banner::Banner;
use vibe_rs::ui::{chat_input, theme};
use vibe_rs::utils::startup_cache::StartupConfig;

fn startup_config() -> StartupConfig {
    let runtime = json!({
        "config": {
            "theme": "mistty-al-pit",
            "activeModel": {"displayName": "model", "thinking": "high"},
            "models": [{}, {}],
        },
        "skills": [],
    });
    StartupConfig::from_runtime("1.0.0", &json!({"runtime": runtime})).expect("config")
}

fn wordmark_fg() -> Option<Color> {
    Banner::default()
        .view(&startup_config(), None, 120)
        .lines()
        .iter()
        .flat_map(|line| line.spans.iter())
        .find(|span| span.content.as_ref() == "MISTTy")
        .expect("wordmark span")
        .style
        .fg
}

#[test]
fn the_wordmark_takes_the_theme_ink_on_al_themes_and_orange_upstream() {
    theme::set_active("mistty-al-pit");
    assert_eq!(wordmark_fg(), Some(theme::foreground()));
    assert_ne!(wordmark_fg(), Some(theme::ORANGE));
    theme::set_active("mistty-al-paper");
    assert_eq!(wordmark_fg(), Some(theme::foreground()));
    theme::set_active("mistral-dark");
    assert_eq!(wordmark_fg(), Some(theme::ORANGE));
}

const WIDTH: u16 = 40;
/// The prompt marker cell: first column of the input row.
const MARKER: (u16, u16) = (0, 1);

fn marker_fg() -> Color {
    let mut app = App::default();
    app.chat_input.input = "hi".into();
    app.chat_input.cursor = 2;
    let mut terminal = Terminal::new(TestBackend::new(WIDTH, 3)).expect("terminal");
    terminal
        .draw(|f| {
            chat_input::draw(&mut app, f, Rect::new(0, 0, WIDTH, 3));
        })
        .expect("draw");
    terminal.backend().buffer()[MARKER].fg
}

#[test]
fn the_prompt_marker_takes_the_input_caret_on_al_themes_and_orange_upstream() {
    theme::set_active("mistty-al-pit");
    assert_eq!(marker_fg(), Color::Rgb(0xE8, 0x55, 0x9A));
    assert_ne!(marker_fg(), theme::ORANGE);
    theme::set_active("mistty-al-paper");
    assert_eq!(marker_fg(), Color::Rgb(0xAE, 0x2C, 0x68));
    theme::set_active("mistral-dark");
    assert_eq!(marker_fg(), theme::ORANGE);
}
