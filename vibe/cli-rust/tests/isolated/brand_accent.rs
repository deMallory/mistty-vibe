//! The brand accent and the user mark stay in the palette on MISTTy's al themes.

use ratatui::style::Color;
use vibe_rs::ui::theme;

#[test]
fn al_themes_collapse_the_brand_accent_onto_their_ink() {
    theme::set_active("mistty-al-pit");
    assert_eq!(theme::brand_accent(), theme::foreground());
    assert_ne!(theme::brand_accent(), theme::ORANGE);
}

#[test]
fn al_paper_collapses_the_brand_accent_too() {
    theme::set_active("mistty-al-paper");
    assert_eq!(theme::brand_accent(), theme::foreground());
    assert_ne!(theme::brand_accent(), theme::ORANGE);
}

#[test]
fn upstream_themes_keep_the_brand_orange() {
    theme::set_active("mistral-dark");
    assert_eq!(theme::brand_accent(), theme::ORANGE);
    theme::set_active("textual-dark");
    assert_eq!(theme::brand_accent(), theme::ORANGE);
}

#[test]
fn the_user_mark_takes_the_input_caret_colour_on_al_themes_only() {
    theme::set_active("mistty-al-pit");
    assert_eq!(theme::user_mark(), Color::Rgb(0xE8, 0x55, 0x9A));
    theme::set_active("mistty-al-paper");
    assert_eq!(theme::user_mark(), Color::Rgb(0xAE, 0x2C, 0x68));
    theme::set_active("mistral-dark");
    assert_eq!(theme::user_mark(), theme::ORANGE);
}
