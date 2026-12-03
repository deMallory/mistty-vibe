//! The sheet component registry: the admitted component leaves and their prop grammar.

use ratatui::buffer::Buffer;
use ratatui::layout::Rect;
use tui_markup::{CheckError, Components, Props};

use crate::ui::banner::petit_chat::{CatVariant, PetitChat};
use crate::ui::theme;

/// The admitted component set. The first leaf is the banner's cat: its painter
/// is the banner's own `PetitChat` render, so no paint logic is duplicated.
/// Every other component name is rejected at parse time.
pub struct MarkupComponents;

impl Components for MarkupComponents {
    fn check(&self, name: &str, props: &Props) -> Result<(), CheckError> {
        match name {
            "banner_cat" => check_banner_cat(props),
            _ => Err(CheckError::UnknownName),
        }
    }

    fn paint(&self, name: &str, props: &Props, rect: Rect, buf: &mut Buffer) {
        if name == "banner_cat" {
            paint_banner_cat(props, rect, buf);
        }
    }
}

/// The cat's prop grammar: `variant` is `lechat` (the default) or `lechonk`;
/// any other prop name or value is a bad prop.
fn check_banner_cat(props: &Props) -> Result<(), CheckError> {
    for (prop, value) in props {
        let reason = match prop.as_str() {
            "variant" if !matches!(value.as_str(), "lechat" | "lechonk") => {
                Some(format!("unknown variant: {value}"))
            }
            "variant" => None,
            _ => Some(format!("unknown prop: {prop}")),
        };
        if let Some(reason) = reason {
            return Err(CheckError::BadProp {
                prop: prop.clone(),
                reason,
            });
        }
    }
    Ok(())
}

/// Paints the cat's starting pose through the banner's own renderer, one grid
/// row per rect row, clipped at the rect's right edge.
fn paint_banner_cat(props: &Props, rect: Rect, buf: &mut Buffer) {
    let variant = match props.get("variant").map(String::as_str) {
        Some("lechonk") => CatVariant::LeChonk,
        _ => CatVariant::LeChat,
    };
    let mut chat = PetitChat::default();
    chat.set_variant(variant);
    let style = theme::text(theme::foreground());
    for (row, line) in chat.render().lines().enumerate() {
        let y = rect.y.saturating_add(row as u16);
        if y >= rect.bottom() {
            break;
        }
        buf.set_stringn(rect.x, y, line, rect.width as usize, style);
    }
}
