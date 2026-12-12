//! The sheet component registry: the admitted component leaves and their prop grammar.

use std::collections::HashSet;

use ratatui::buffer::Buffer;
use ratatui::layout::Rect;
use tui_markup::{CheckError, Components, Props};

use crate::selection::region::RowSpan;
use crate::ui::banner::petit_chat::{CatVariant, PetitChat};
use crate::ui::braille_renderer::render_braille;
use crate::ui::copy_light::{gradient, wave, FRAME};
use crate::ui::markdown;
use crate::ui::theme;

/// The admitted component set. The first leaf is the banner's cat: its painter
/// is the banner's own `PetitChat` render, so no paint logic is duplicated.
/// The second is the copy light's wave: its painter is `wave::paint` itself.
/// The third is the markdown body: its painter is `markdown::render` itself.
/// The fourth is the braille grid: its painter is `render_braille` itself.
/// Every other component name is rejected at parse time.
pub struct MarkupComponents;

impl Components for MarkupComponents {
    fn check(&self, name: &str, props: &Props) -> Result<(), CheckError> {
        match name {
            "banner_cat" => check_banner_cat(props),
            "copy_wave" => check_copy_wave(props),
            "markdown_leaf" => check_markdown_leaf(props),
            "braille_grid" => check_braille_grid(props),
            _ => Err(CheckError::UnknownName),
        }
    }

    fn paint(&self, name: &str, props: &Props, rect: Rect, buf: &mut Buffer) {
        match name {
            "banner_cat" => paint_banner_cat(props, rect, buf),
            "copy_wave" => paint_copy_wave(props, rect, buf),
            "markdown_leaf" => paint_markdown_leaf(props, rect, buf),
            "braille_grid" => paint_braille_grid(props, rect, buf),
            _ => {}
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

/// The wave's prop grammar: `ms` is the light's position in the sweep, a
/// float; any other prop name or value is a bad prop.
fn check_copy_wave(props: &Props) -> Result<(), CheckError> {
    for (prop, value) in props {
        let reason = match prop.as_str() {
            "ms" if value.parse::<f32>().is_err() => Some(format!("ms is not a float: {value}")),
            "ms" => None,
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

/// Paints the wave through the copy light's own renderer. The spans are the
/// leaf's own rect rows, so the light crosses the leaf itself; the blur is
/// the animation's own frame period, and the gradient the theme's.
fn paint_copy_wave(props: &Props, rect: Rect, buf: &mut Buffer) {
    let ms = props
        .get("ms")
        .and_then(|value| value.parse::<f32>().ok())
        .unwrap_or(0.0);
    let spans: Vec<RowSpan> = (rect.y..rect.bottom())
        .map(|y| (y, rect.x, rect.right().saturating_sub(1)))
        .collect();
    let Some(gradient) = gradient::gradient() else {
        return;
    };
    wave::paint(buf, &spans, ms, FRAME.as_secs_f32() * 1000.0, gradient);
}

/// The markdown leaf's prop grammar: `text` is required and non-empty; any
/// other prop name or value is a bad prop.
fn check_markdown_leaf(props: &Props) -> Result<(), CheckError> {
    for (prop, value) in props {
        let reason = match prop.as_str() {
            "text" if value.is_empty() => Some("text is empty".to_owned()),
            "text" => None,
            _ => Some(format!("unknown prop: {prop}")),
        };
        if let Some(reason) = reason {
            return Err(CheckError::BadProp {
                prop: prop.clone(),
                reason,
            });
        }
    }
    match props.get("text") {
        Some(text) if !text.is_empty() => Ok(()),
        _ => Err(CheckError::BadProp {
            prop: "text".to_owned(),
            reason: "text is required and non-empty".to_owned(),
        }),
    }
}

/// Paints the markdown body through the module's own render, one line per
/// rect row from the top, clipped at the rect's bottom row.
fn paint_markdown_leaf(props: &Props, rect: Rect, buf: &mut Buffer) {
    let text = props.get("text").map(String::as_str).unwrap_or("");
    for (row, line) in markdown::render(text, rect.width).into_iter().enumerate() {
        let y = rect.y.saturating_add(row as u16);
        if y >= rect.bottom() {
            break;
        }
        buf.set_line(rect.x, y, &line, rect.width);
    }
}

/// The braille grid's prop grammar: `dots` is a required non-empty list of
/// x,y integer pairs; `width` and `height` are required positive integers;
/// any other prop name or value is a bad prop.
fn check_braille_grid(props: &Props) -> Result<(), CheckError> {
    for (prop, value) in props {
        let reason = match prop.as_str() {
            "dots" => parse_dots(value).err(),
            "width" | "height" => match value.parse::<i16>() {
                Ok(n) if n > 0 => None,
                Ok(_) => Some(format!("{prop} must be positive: {value}")),
                Err(_) => Some(format!("{prop} is not an integer: {value}")),
            },
            _ => Some(format!("unknown prop: {prop}")),
        };
        if let Some(reason) = reason {
            return Err(CheckError::BadProp {
                prop: prop.clone(),
                reason,
            });
        }
    }
    for prop in ["dots", "width", "height"] {
        if !props.contains_key(prop) {
            return Err(CheckError::BadProp {
                prop: prop.to_owned(),
                reason: "required prop is missing".to_owned(),
            });
        }
    }
    Ok(())
}

/// Parses the `dots` prop: space-separated x,y integer pairs. The set is the
/// truth, so dot order does not matter.
fn parse_dots(value: &str) -> Result<HashSet<(i16, i16)>, String> {
    let mut dots = HashSet::new();
    for pair in value.split_whitespace() {
        let mut coords = pair.split(',');
        let (Some(x), Some(y), None) = (coords.next(), coords.next(), coords.next()) else {
            return Err(format!("dot is not an x,y pair: {pair}"));
        };
        let (Ok(x), Ok(y)) = (x.parse::<i16>(), y.parse::<i16>()) else {
            return Err(format!("dot has a non-integer coordinate: {pair}"));
        };
        dots.insert((x, y));
    }
    if dots.is_empty() {
        return Err("dots is empty".to_owned());
    }
    Ok(dots)
}

/// Paints the braille grid through the renderer's own render, one grid row per
/// rect row from the top, clipped at the rect's bottom row.
fn paint_braille_grid(props: &Props, rect: Rect, buf: &mut Buffer) {
    let dots = parse_dots(props.get("dots").map(String::as_str).unwrap_or("")).unwrap_or_default();
    let width = props
        .get("width")
        .and_then(|value| value.parse::<i16>().ok())
        .unwrap_or(0);
    let height = props
        .get("height")
        .and_then(|value| value.parse::<i16>().ok())
        .unwrap_or(0);
    let style = theme::text(theme::foreground());
    for (row, line) in render_braille(&dots, width, height).split('\n').enumerate() {
        let y = rect.y.saturating_add(row as u16);
        if y >= rect.bottom() {
            break;
        }
        buf.set_stringn(rect.x, y, line, rect.width as usize, style);
    }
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
