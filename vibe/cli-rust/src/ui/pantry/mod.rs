//! The component pantry (MTY-1253): the storybook of ported components, browsable from `/tools`.
//!
//! The stories are markup sheets embedded at compile time, so the pantry
//! never reads, and never paints, a filesystem path.

pub mod markup;
pub mod markup_components;
pub mod markup_palette;
mod stories;

use ratatui::buffer::Buffer;
use ratatui::layout::Rect;
use tui_markup::Sheet;

pub use markup_components::MarkupComponents;
pub use markup_palette::MarkupPalette;

/// One story: a named markup sheet.
pub struct Story {
    pub group: String,
    pub name: String,
    pub description: String,
    /// `None` when the sheet failed to parse: it renders nothing.
    pub sheet: Option<Sheet>,
}

impl Story {
    /// One markup story from an embedded sheet.
    pub fn sheet(story: markup::SheetStory) -> Story {
        Story {
            group: "Sheet".into(),
            name: story.name,
            description: story.description,
            sheet: story.sheet,
        }
    }

    /// Paints the story into `area` of `buf`.
    pub fn render(&self, area: Rect, buf: &mut Buffer) {
        if let Some(sheet) = &self.sheet {
            markup::render(sheet, area, &MarkupPalette, &MarkupComponents, buf);
        }
    }
}

/// Every embedded sheet as a pantry story.
pub fn stories() -> Vec<Story> {
    stories::catalog()
}
