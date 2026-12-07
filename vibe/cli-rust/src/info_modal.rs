//! The info modal: opened by the statusline menu's `i` hint; while open it owns
//! every key and paste, and any key closes it (MTY-1252).

use ratatui::style::Style;
use ratatui::text::{Line, Span};

use crate::app::App;
use crate::hints::{self, Hint};
use crate::ui::theme;
use crate::utils::text::wrap_hard;

/// Open the modal.
pub fn open(app: &mut App) {
    app.info_modal.open = true;
}

/// Close the modal.
pub fn close(app: &mut App) {
    app.info_modal.open = false;
}

/// The modal's key hints: any key closes it, the footer shows `esc` (vibe-tui-controls).
pub fn hints() -> Vec<Hint> {
    vec![hints::CLOSE]
}

/// The modal's rows at `width` cells: the banner's info block, then the promo,
/// then the active notice, each wrapped so the box holds them whole.
pub fn rows(app: &App, width: usize) -> Vec<Line<'static>> {
    let mut rows = app
        .view
        .banner
        .info_lines(&app.session.startup_config, None);
    if let Some(promo) = &app.view.promo {
        rows.push(Line::from(""));
        let style = Style::default().fg(theme::secondary());
        rows.extend(
            wrap_hard(promo, width)
                .into_iter()
                .map(|row| Line::from(Span::styled(row, style))),
        );
    }
    if let Some(notice) = &app.overlays.notice {
        rows.push(Line::from(""));
        let style = Style::default().fg(theme::foreground());
        rows.extend(
            wrap_hard(&notice.text, width)
                .into_iter()
                .map(|row| Line::from(Span::styled(row, style))),
        );
    }
    rows
}
