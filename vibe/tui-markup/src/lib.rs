//! tui-markup: the curated sheet-markup pipeline (MTY-710), slices 1-3: the
//! strict parser, cell-unit flexbox layout, and the paint pass.
//!
//! A leaf crate with no dependency on vibe-rs. This crate holds the dialect's
//! grammar, the node tree, cell-unit layout, text paint, and the
//! `Palette`/`Components` contracts a consumer provides.

mod attrs;
mod contracts;
mod layout;
mod lexer;
mod model;
mod paint;
mod parser;
mod report;
mod text;

pub use contracts::{CheckError, Components, Palette};
pub use layout::{lay_out, Rects};
pub use model::{
    Align, ComponentLeaf, Direction, Flex, Justify, Node, NodeKind, Overflow, Props, Sheet,
    StyleSpec, TextLeaf, Token,
};
pub use paint::paint;
pub use parser::{parse, MAX_NODES, MAX_SHEET_BYTES, MAX_TEXT_CHARS};
pub use report::{ParseReport, Reason};
