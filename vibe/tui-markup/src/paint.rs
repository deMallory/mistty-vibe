//! The paint pass (MTY-715 slice 3, docs/design/html-to-tui-pipeline.md 7.4).
//!
//! Every node paints into its laid-out rectangle: a styled box fills its
//! cells with the token's ground, a text leaf renders its glyphs with the
//! token's ink, inheriting the enclosing boxes' fill unless it names its own
//! token, and a component leaf delegates to the registry. The `invert`
//! keyword swaps the resolved pair. Children clip at their box's boundary:
//! layout already intersects every rectangle with its parent's.

use ratatui::buffer::Buffer;
use ratatui::layout::Rect;
use ratatui::style::{Color, Style};

use crate::contracts::{Components, Palette};
use crate::layout::Rects;
use crate::model::{Node, NodeKind, Sheet, StyleSpec};
use crate::text;

/// Paints every node of `sheet` into `buf` at its laid-out rectangle.
pub fn paint(
    sheet: &Sheet,
    rects: &Rects,
    palette: &dyn Palette,
    components: &dyn Components,
    buf: &mut Buffer,
) {
    walk(
        &sheet.root,
        &mut Vec::new(),
        None,
        rects,
        palette,
        components,
        buf,
    );
}

/// Walks the tree, carrying the fill of the innermost enclosing styled box.
fn walk(
    node: &Node,
    path: &mut Vec<usize>,
    fill: Option<Color>,
    rects: &Rects,
    palette: &dyn Palette,
    components: &dyn Components,
    buf: &mut Buffer,
) {
    let rect = rects.get(path).unwrap_or(Rect::new(0, 0, 0, 0));
    match &node.kind {
        NodeKind::Sheet => {
            for (index, child) in node.children.iter().enumerate() {
                path.push(index);
                walk(child, path, fill, rects, palette, components, buf);
                path.pop();
            }
        }
        NodeKind::Box(flex) => {
            let mut child_fill = fill;
            if let Some(spec) = flex.style {
                let bg = resolve(palette, spec).bg;
                fill_cells(buf, rect, bg);
                child_fill = bg;
            }
            for (index, child) in node.children.iter().enumerate() {
                path.push(index);
                walk(child, path, child_fill, rects, palette, components, buf);
                path.pop();
            }
        }
        NodeKind::Text(leaf) => {
            let style = match leaf.style {
                Some(spec) => resolve(palette, spec),
                None => Style {
                    bg: fill,
                    ..Style::default()
                },
            };
            text::render(buf, rect, leaf, style);
        }
        NodeKind::Component(leaf) => {
            let rect = rect.intersection(buf.area);
            if rect.width > 0 && rect.height > 0 {
                components.paint(&leaf.name, &leaf.props, rect, buf);
            }
        }
    }
}

/// Resolves a style spec to its pair, swapping when `invert` is set.
fn resolve(palette: &dyn Palette, spec: StyleSpec) -> Style {
    let mut style = palette.resolve(spec.token);
    if spec.invert {
        std::mem::swap(&mut style.fg, &mut style.bg);
    }
    style
}

/// Fills every cell of `rect` with `color`.
fn fill_cells(buf: &mut Buffer, rect: Rect, color: Option<Color>) {
    let Some(color) = color else {
        return;
    };
    let rect = rect.intersection(buf.area);
    for y in rect.top()..rect.bottom() {
        for x in rect.left()..rect.right() {
            buf[(x, y)].set_bg(color);
        }
    }
}
