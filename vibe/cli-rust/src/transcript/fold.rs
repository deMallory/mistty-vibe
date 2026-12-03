//! The three-state disclosure of one foldable entry: collapsed, preview, expanded.
//!
//! The state rides the shared `expanded` id set: an expanded id sits in the set
//! under its own key, a preview-folded id under [`PREVIEW_PREFIX`] + id, and a
//! collapsed id under neither, so every existing reader of `expanded` keeps working.

use std::collections::HashSet;

use crate::server::BodyLine;

/// Key prefix marking a preview-folded id inside the shared `expanded` set.
pub const PREVIEW_PREFIX: &str = "fold-preview:";
/// Result body rows a preview shows before its ellipsis.
pub const PREVIEW_HEAD: usize = 5;
/// Result body rows a preview shows after its ellipsis.
pub const PREVIEW_TAIL: usize = 3;
/// A body of at most this many rows skips the preview state.
pub const PREVIEW_MAX: usize = PREVIEW_HEAD + PREVIEW_TAIL;
/// The muted row a preview folds a long body's middle into.
pub const ELLIPSIS: &str = "…";

/// One foldable entry's disclosure state.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum Disclosure {
    #[default]
    Collapsed,
    Preview,
    Expanded,
}

impl Disclosure {
    /// The disclosure `id` is in inside `expanded`.
    pub fn of(expanded: &HashSet<String>, id: &str) -> Self {
        if expanded.contains(id) {
            Self::Expanded
        } else if expanded.contains(&preview_key(id)) {
            Self::Preview
        } else {
            Self::Collapsed
        }
    }

    /// The next state in the cycle; a body that does not outgrow the preview
    /// jumps straight from collapsed to expanded.
    pub fn cycle(self, peek_cut: bool) -> Self {
        match self {
            Self::Collapsed if peek_cut => Self::Preview,
            Self::Collapsed => Self::Expanded,
            Self::Preview => Self::Expanded,
            Self::Expanded => Self::Collapsed,
        }
    }

    /// The glyph the disclosure header shows; only glyphs the theme already uses.
    pub fn marker(self) -> &'static str {
        match self {
            Self::Collapsed => "⏵",
            Self::Preview => ELLIPSIS,
            Self::Expanded => "⏷",
        }
    }

    /// Write this state back into `expanded` for `id`.
    pub fn apply(self, expanded: &mut HashSet<String>, id: &str) {
        expanded.remove(id);
        expanded.remove(&preview_key(id));
        match self {
            Self::Collapsed => {}
            Self::Preview => {
                expanded.insert(preview_key(id));
            }
            Self::Expanded => {
                expanded.insert(id.to_owned());
            }
        }
    }
}

/// The `expanded`-set key marking `id` as preview-folded.
pub fn preview_key(id: &str) -> String {
    format!("{PREVIEW_PREFIX}{id}")
}

/// Whether `body` is long enough to earn a preview state.
pub fn outgrows_preview(body: &[BodyLine]) -> bool {
    body.len() > PREVIEW_MAX
}

/// The preview cut of `body`: head rows, the muted ellipsis, tail rows.
pub fn peek(body: &[BodyLine]) -> Vec<BodyLine> {
    if !outgrows_preview(body) {
        return body.to_vec();
    }
    let mut cut: Vec<BodyLine> = body.iter().take(PREVIEW_HEAD).cloned().collect();
    cut.push(BodyLine::from(ELLIPSIS.to_owned()));
    cut.extend(body.iter().skip(body.len() - PREVIEW_TAIL).cloned());
    cut
}
