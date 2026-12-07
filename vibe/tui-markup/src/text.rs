//! Text-leaf rendering: truncate, wrap, and clip in cell units (MTY-715 slice 3).
//!
//! Grapheme clusters never split, and a double-width glyph straddling a
//! boundary moves whole. Truncate clips to the rectangle and writes the
//! ellipsis in the last cell, only when clipping occurred; wrap breaks at
//! word boundaries, breaks a word wider than the line at grapheme-cluster
//! boundaries, and clips lines beyond the rectangle's height; clip cuts
//! without an ellipsis.

use ratatui::buffer::Buffer;
use ratatui::layout::Rect;
use ratatui::style::Style;
use unicode_segmentation::UnicodeSegmentation;
use unicode_width::UnicodeWidthStr;

use crate::model::{Overflow, TextLeaf};

/// The ellipsis written in the last cell of a truncated line.
const ELLIPSIS: &str = "\u{2026}";

/// Renders a text leaf into its rectangle with the given style.
pub fn render(buf: &mut Buffer, rect: Rect, leaf: &TextLeaf, style: Style) {
    if rect.width == 0 || rect.height == 0 {
        return;
    }
    match leaf.overflow {
        Overflow::Truncate => truncate(buf, rect, &leaf.text, style),
        Overflow::Wrap => wrap(buf, rect, &leaf.text, style),
        Overflow::Clip => clip(buf, rect, &leaf.text, style),
    }
}

/// Truncate: one line, clipped to the rectangle, with the ellipsis in the
/// last cell when clipping occurred. A wide glyph that straddles the cut
/// moves whole, and the cells it leaves behind still take the style.
fn truncate(buf: &mut Buffer, rect: Rect, text: &str, style: Style) {
    let clusters = graphemes(text);
    let full: u16 = clusters.iter().map(|cluster| width(cluster)).sum();
    if full <= rect.width {
        place_line(buf, rect, 0, &clusters, style);
        return;
    }
    let content = rect.width - 1;
    let mut x = 0;
    for cluster in &clusters {
        let placed = put(buf, rect, x, 0, cluster, style, content);
        if placed == 0 {
            break;
        }
        x += placed;
    }
    for x in x..content {
        if let Some(cell) = buf.cell_mut((rect.x + x, rect.y)) {
            cell.set_style(style);
        }
    }
    put(buf, rect, rect.width - 1, 0, ELLIPSIS, style, rect.width);
}

/// Wrap: greedy word wrap; a word wider than the line breaks at grapheme
/// cluster boundaries; lines beyond the rectangle's height clip. A zero-width
/// word places nothing, not even a space; a glyph too wide for the line even
/// at its start is dropped without burning a row.
fn wrap(buf: &mut Buffer, rect: Rect, text: &str, style: Style) {
    let mut y: u16 = 0;
    let mut x: u16 = 0;
    for word in text.split(' ') {
        if word.is_empty() {
            continue;
        }
        let clusters = graphemes(word);
        let word_width: u16 = clusters.iter().map(|cluster| width(cluster)).sum();
        if word_width == 0 {
            continue;
        }
        let start = if x > 0 { x.saturating_add(1) } else { x };
        if start.saturating_add(word_width) <= rect.width {
            if x > 0 {
                put(buf, rect, x, y, " ", style, rect.width);
                x += 1;
            }
            for cluster in &clusters {
                x += put(buf, rect, x, y, cluster, style, rect.width);
            }
        } else if word_width <= rect.width {
            y += 1;
            x = 0;
            if y >= rect.height {
                return;
            }
            for cluster in &clusters {
                x += put(buf, rect, x, y, cluster, style, rect.width);
            }
        } else {
            if x > 0 {
                put(buf, rect, x, y, " ", style, rect.width);
                x += 1;
            }
            for cluster in &clusters {
                if x >= rect.width {
                    y += 1;
                    x = 0;
                    if y >= rect.height {
                        return;
                    }
                }
                let placed = put(buf, rect, x, y, cluster, style, rect.width);
                if placed == 0 {
                    if width(cluster) > rect.width {
                        continue;
                    }
                    y += 1;
                    x = 0;
                    if y >= rect.height {
                        return;
                    }
                    x += put(buf, rect, x, y, cluster, style, rect.width);
                } else {
                    x += placed;
                }
            }
        }
    }
}

/// Clip: one line, cut at the rectangle, no ellipsis.
fn clip(buf: &mut Buffer, rect: Rect, text: &str, style: Style) {
    place_line(buf, rect, 0, &graphemes(text), style);
}

/// The height in cells `text` occupies under `wrap` at `limit`, mirroring the
/// wrap painter's line breaking without a buffer: greedy word wrap, a word
/// wider than the line breaks at grapheme-cluster boundaries, a zero-width
/// word places nothing, and a glyph too wide for the line drops without
/// burning a row.
pub fn wrapped_height(text: &str, limit: u16) -> u16 {
    if limit == 0 {
        return 0;
    }
    let mut y: u16 = 0;
    let mut x: u16 = 0;
    for word in text.split(' ') {
        if word.is_empty() {
            continue;
        }
        let clusters = graphemes(word);
        let word_width: u16 = clusters.iter().map(|cluster| width(cluster)).sum();
        if word_width == 0 {
            continue;
        }
        let start = if x > 0 { x.saturating_add(1) } else { x };
        if start.saturating_add(word_width) <= limit {
            x = start + word_width;
        } else if word_width <= limit {
            y += 1;
            x = word_width;
        } else {
            if x > 0 {
                x += 1;
            }
            for cluster in &clusters {
                if x >= limit {
                    y += 1;
                    x = 0;
                }
                let cluster_width = width(cluster);
                if x.saturating_add(cluster_width) > limit {
                    if cluster_width > limit {
                        continue;
                    }
                    y += 1;
                    x = 0;
                }
                x += cluster_width;
            }
        }
    }
    y + 1
}

/// The minimum width of a wrapped `text`: its widest word.
pub fn min_content_width(text: &str) -> u16 {
    text.split(' ')
        .filter(|word| !word.is_empty())
        .map(|word| graphemes(word).iter().map(|cluster| width(cluster)).sum())
        .max()
        .unwrap_or(0)
}

/// Places clusters left to right on row `y`, stopping at the first that does
/// not fit whole.
fn place_line(buf: &mut Buffer, rect: Rect, y: u16, clusters: &[&str], style: Style) {
    let mut x = 0;
    for cluster in clusters {
        let placed = put(buf, rect, x, y, cluster, style, rect.width);
        if placed == 0 {
            break;
        }
        x += placed;
    }
}

/// Places one grapheme cluster at (`x`, `y`) of `rect` when it fits within
/// `limit` cells; returns the cells it occupies, or 0 when it straddles the
/// boundary and moves whole.
fn put(
    buf: &mut Buffer,
    rect: Rect,
    x: u16,
    y: u16,
    cluster: &str,
    style: Style,
    limit: u16,
) -> u16 {
    let width = width(cluster);
    if width == 0 || x.saturating_add(width) > limit {
        return 0;
    }
    let Some(cell) = buf.cell_mut((rect.x.saturating_add(x), rect.y.saturating_add(y))) else {
        return width;
    };
    cell.set_symbol(cluster);
    cell.set_style(style);
    if width == 2 {
        let next = (rect.x.saturating_add(x + 1), rect.y.saturating_add(y));
        if let Some(cell) = buf.cell_mut(next) {
            cell.set_symbol("");
            cell.set_style(style);
        }
    }
    width
}

/// The grapheme clusters of `text`, without control or zero-width clusters.
fn graphemes(text: &str) -> Vec<&str> {
    text.graphemes(true)
        .filter(|cluster| !cluster.contains(|ch: char| ch.is_control()))
        .filter(|cluster| width(cluster) > 0)
        .collect()
}

/// The cell width of one grapheme cluster.
fn width(cluster: &str) -> u16 {
    UnicodeWidthStr::width(cluster) as u16
}
