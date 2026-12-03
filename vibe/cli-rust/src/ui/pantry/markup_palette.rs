//! The sheet palette: the markup dialect's tokens through the theme registry.

use ratatui::style::Style;
use tui_markup::{Palette, Token};

use crate::ui::theme;

/// Resolves the dialect's tokens through the active theme. Each token's
/// resolved (foreground, background) pair: ink is the theme's foreground on
/// its background, ground is the background on itself, you is primary on the
/// background, secondary is secondary on the background, and surface is
/// surface on the background.
pub struct MarkupPalette;

impl Palette for MarkupPalette {
    fn resolve(&self, token: Token) -> Style {
        let active = theme::active();
        let ink = match token {
            Token::Ink => active.foreground,
            Token::Ground => active.background,
            Token::You => active.primary,
            Token::Secondary => active.secondary,
            Token::Surface => active.surface,
        };
        Style::default().fg(ink).bg(active.background)
    }
}
