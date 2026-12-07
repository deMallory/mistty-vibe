//! The sheet stories and the render pass (MTY-715 slices 3 and 5, ported in MTY-1253).

use ratatui::buffer::Buffer;
use ratatui::layout::{Rect, Size};
use tui_markup::{lay_out, paint, parse, Components, Palette, Sheet};

/// One embedded sheet as a pantry story: `sheet:` plus the name, so it
/// cannot collide with hand-ported names.
pub struct SheetStory {
    pub name: String,
    pub description: String,
    /// `None` when the sheet failed to parse: it renders nothing.
    pub sheet: Option<Sheet>,
}

/// Builds one story from sheet text. A parse failure keeps the story with the
/// report as its description; the report names the story, never a filesystem
/// path, so goldens stay checkout-independent.
pub fn story_from_text(name: &str, text: &str, components: &dyn Components) -> SheetStory {
    let name = format!("sheet:{name}");
    match parse(text, components) {
        Ok(sheet) => SheetStory {
            name,
            description: "a curated markup sheet".to_string(),
            sheet: Some(sheet),
        },
        Err(report) => SheetStory {
            name: name.clone(),
            description: report.at_file(&name).to_string(),
            sheet: None,
        },
    }
}

/// Renders a sheet into `area`: layout at the area's size, paint, then blit
/// at the area's offset (pantry panes are not at the origin).
pub fn render(
    sheet: &Sheet,
    area: Rect,
    palette: &dyn Palette,
    components: &dyn Components,
    buf: &mut Buffer,
) {
    let viewport = Size::new(area.width, area.height);
    let rects = lay_out(sheet, viewport);
    let mut local = Buffer::empty(Rect::new(0, 0, area.width, area.height));
    paint(sheet, &rects, palette, components, &mut local);
    for y in 0..area.height {
        for x in 0..area.width {
            if let Some(cell) = buf.cell_mut((area.x + x, area.y + y)) {
                *cell = local[(x, y)].clone();
            }
        }
    }
}
