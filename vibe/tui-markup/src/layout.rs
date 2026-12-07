//! Slice 2: cell-unit flexbox layout (MTY-715, docs/design/html-to-tui-pipeline.md 7.4).
//!
//! Taffy computes in f32 with its own rounding disabled; every node's edges
//! then round to the nearest cell as absolute coordinates, halves up, minimum
//! zero, and the rectangle intersects its parent's. The sheet root fills the
//! viewport and stacks its top-level boxes in a column, so a root child's
//! `grow` fills height while an admitted `w` still fixes its width.

use std::collections::BTreeMap;

use ratatui::layout::{Rect, Size};
use taffy::{
    compute_leaf_layout, AlignItems, AlignSelf, AvailableSpace, Dimension, FlexDirection,
    JustifyContent, LayoutInput, LayoutOutput, LengthPercentage, NodeId, Style, TaffyTree,
    TraversePartialTree,
};
use unicode_width::UnicodeWidthStr;

use crate::model::{Align, Direction, Flex, Justify, Node, NodeKind, Overflow, Sheet};

/// Maps each node of a sheet to its cell rectangle, keyed by the node's path
/// of child indices from the root (the root's path is empty).
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Rects {
    map: BTreeMap<Vec<usize>, Rect>,
}

impl Rects {
    /// The rectangle of the node at `path`, if the sheet has that node.
    pub fn get(&self, path: &[usize]) -> Option<Rect> {
        self.map.get(path).copied()
    }

    /// Every node's path and rectangle, in path order.
    pub fn iter(&self) -> impl Iterator<Item = (&[usize], Rect)> + '_ {
        self.map.iter().map(|(path, rect)| (path.as_slice(), *rect))
    }
}

/// The measure context of a text leaf: its text and its overflow rule.
type TextContext = (String, Overflow);

/// Lays out `sheet` in cell units at `viewport`; one unit is one terminal cell.
pub fn lay_out(sheet: &Sheet, viewport: Size) -> Rects {
    let mut tree = TaffyTree::<TextContext>::new();
    tree.disable_rounding();
    let root = build(&mut tree, &sheet.root, viewport);
    let space = taffy::Size {
        width: AvailableSpace::Definite(f32::from(viewport.width)),
        height: AvailableSpace::Definite(f32::from(viewport.height)),
    };
    tree.compute_layout_with_measure(root, space, measure)
        .expect("taffy lays out a well-formed tree");
    let mut map = BTreeMap::new();
    collect(
        &tree,
        root,
        &mut Vec::new(),
        0.0,
        0.0,
        Rect::new(0, 0, viewport.width, viewport.height),
        &mut map,
    );
    Rects { map }
}

/// Builds the taffy node for `node` and its subtree, returning its id.
fn build(tree: &mut TaffyTree<TextContext>, node: &Node, viewport: Size) -> NodeId {
    match &node.kind {
        NodeKind::Sheet => {
            let mut style = Style::DEFAULT;
            style.flex_direction = FlexDirection::Column;
            style.size = taffy::Size {
                width: Dimension::length(f32::from(viewport.width)),
                height: Dimension::length(f32::from(viewport.height)),
            };
            attach(tree, style, node, viewport)
        }
        NodeKind::Box(flex) => attach(tree, box_style(flex), node, viewport),
        NodeKind::Text(text) => tree
            .new_leaf_with_context(Style::DEFAULT, (text.text.clone(), text.overflow))
            .expect("taffy admits a text leaf"),
        NodeKind::Component(_) => {
            let mut style = Style::DEFAULT;
            style.flex_grow = 1.0;
            style.flex_basis = Dimension::length(0.0);
            style.align_self = Some(AlignSelf::STRETCH);
            tree.new_leaf(style).expect("taffy admits a component leaf")
        }
    }
}

/// Creates a container node with `style` and builds its children under it.
fn attach(tree: &mut TaffyTree<TextContext>, style: Style, node: &Node, viewport: Size) -> NodeId {
    let id = tree.new_leaf(style).expect("taffy admits a container node");
    for child in &node.children {
        let child_id = build(tree, child, viewport);
        tree.add_child(id, child_id).expect("taffy links a child");
    }
    id
}

/// Maps a box's admitted flex attributes to a taffy style, in cell units.
/// An absent `basis` is auto sizing; only an explicit `basis="0"` is a
/// definite zero basis.
fn box_style(flex: &Flex) -> Style {
    let mut style = Style::DEFAULT;
    style.flex_direction = match flex.direction {
        Direction::Row => FlexDirection::Row,
        Direction::Column => FlexDirection::Column,
    };
    style.flex_grow = flex.grow as f32;
    style.flex_shrink = flex.shrink as f32;
    style.flex_basis = match flex.basis {
        None => Dimension::auto(),
        Some(basis) => Dimension::length(basis as f32),
    };
    style.gap = taffy::Size {
        width: LengthPercentage::length(flex.gap as f32),
        height: LengthPercentage::length(flex.gap as f32),
    };
    style.align_items = match flex.align {
        Align::Start => AlignItems::START,
        Align::Center => AlignItems::CENTER,
        Align::End => AlignItems::END,
        Align::Stretch => AlignItems::STRETCH,
    };
    style.justify_content = match flex.justify {
        Justify::Start => JustifyContent::START,
        Justify::Center => JustifyContent::CENTER,
        Justify::End => JustifyContent::END,
        Justify::Between => JustifyContent::SPACE_BETWEEN,
    };
    if let Some(w) = flex.w {
        style.size.width = Dimension::length(w as f32);
    }
    if let Some(h) = flex.h {
        style.size.height = Dimension::length(h as f32);
    }
    style
}

/// Measures a text leaf: its natural width is one line of the text
/// (`MaxContent`), its minimum width is its longest word (`MinContent`), and
/// under `wrap` its height is the wrapped line count at the definite width,
/// using the paint pass's own word and grapheme wrapping. `truncate` and
/// `clip` stay one line. Every other leaf falls back to taffy's default leaf
/// sizing, so an admitted `w`/`h` still applies.
fn measure(
    inputs: LayoutInput,
    _node: NodeId,
    context: Option<&mut TextContext>,
    style: &Style,
) -> LayoutOutput {
    match context {
        Some((text, overflow)) => {
            let natural = UnicodeWidthStr::width(text.as_str()) as f32;
            let min = match overflow {
                Overflow::Wrap => crate::text::min_content_width(text) as f32,
                Overflow::Truncate | Overflow::Clip => 1.0,
            };
            let width = match inputs.available_space.width {
                AvailableSpace::MinContent => min,
                _ => inputs.known_dimensions.width.unwrap_or(natural),
            };
            let height = match inputs.known_dimensions.height {
                Some(h) => h,
                None => match overflow {
                    Overflow::Wrap => match definite_width(inputs) {
                        Some(w) => crate::text::wrapped_height(text, to_cell(w)) as f32,
                        None => 1.0,
                    },
                    Overflow::Truncate | Overflow::Clip => 1.0,
                },
            };
            let size = taffy::Size { width, height };
            LayoutOutput::from_sizes(size, taffy::Rect::new(0.0, size.width, 0.0, size.height))
        }
        None => compute_leaf_layout(inputs, style, |_, _| 0.0, |_, _| taffy::Size::ZERO),
    }
}

/// The definite width available to a text leaf, if any.
fn definite_width(inputs: LayoutInput) -> Option<f32> {
    match inputs.known_dimensions.width {
        Some(w) => Some(w),
        None => match inputs.available_space.width {
            AvailableSpace::Definite(w) => Some(w),
            _ => None,
        },
    }
}

/// Walks the laid-out taffy tree, rounding each node's edges to cells as
/// absolute coordinates and intersecting the rectangle with its parent's; a
/// child fully outside its parent gets a zero rectangle.
fn collect(
    tree: &TaffyTree<TextContext>,
    id: NodeId,
    path: &mut Vec<usize>,
    abs_x: f32,
    abs_y: f32,
    parent: Rect,
    map: &mut BTreeMap<Vec<usize>, Rect>,
) {
    let layout = tree.layout(id).expect("taffy laid out the node");
    let x0 = to_cell(abs_x + layout.location.x);
    let y0 = to_cell(abs_y + layout.location.y);
    let x1 = to_cell(abs_x + layout.location.x + layout.size.width);
    let y1 = to_cell(abs_y + layout.location.y + layout.size.height);
    let rect = Rect::new(x0, y0, x1.saturating_sub(x0), y1.saturating_sub(y0)).intersection(parent);
    map.insert(path.clone(), rect);
    for (index, child) in tree.child_ids(id).enumerate() {
        path.push(index);
        collect(
            tree,
            child,
            path,
            abs_x + layout.location.x,
            abs_y + layout.location.y,
            rect,
            map,
        );
        path.pop();
    }
}

/// Rounds a computed edge to the nearest cell, halves up, minimum zero.
fn to_cell(value: f32) -> u16 {
    let rounded = (value + 0.5).floor();
    if rounded <= 0.0 {
        0
    } else {
        rounded as u16
    }
}
