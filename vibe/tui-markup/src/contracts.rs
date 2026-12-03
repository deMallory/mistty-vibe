//! Crate contracts: the palette and component registry the consumer provides.

use ratatui::buffer::Buffer;
use ratatui::layout::Rect;
use ratatui::style::Style;

use crate::model::{Props, Token};

/// Resolves a semantic token to a style; implemented by vibe-rs against the theme registry.
pub trait Palette {
    fn resolve(&self, token: Token) -> Style;
}

/// Why a component's `check` rejected a name or its props.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum CheckError {
    /// The name is not in the admitted set.
    UnknownName,
    /// A prop is unknown or its value is malformed; `prop` names the prop.
    BadProp { prop: String, reason: String },
}

/// Registered component painters; `check` admits names and props at parse time.
pub trait Components {
    /// Admits `name` and validates `props`; the typed error classifies the
    /// failure as `unknown-component` or `bad-prop` in the parse report.
    fn check(&self, name: &str, props: &Props) -> Result<(), CheckError>;
    /// Paints a component `check` admitted into its rectangle.
    fn paint(&self, name: &str, props: &Props, rect: Rect, buf: &mut Buffer);
}
