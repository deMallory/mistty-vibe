//! Node tree types for a parsed sheet.

use std::collections::BTreeMap;

/// String-to-string prop map of a component leaf.
pub type Props = BTreeMap<String, String>;

/// One semantic material token; resolved by the palette owner at paint time.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Token {
    Ink,
    Ground,
    You,
    Secondary,
    Surface,
}

/// A `style` attribute: one token plus the optional `invert` keyword.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct StyleSpec {
    pub token: Token,
    pub invert: bool,
}

/// Flex direction of a box.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Direction {
    Row,
    Column,
}

/// Cross-axis alignment of a box's children.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Align {
    Start,
    Center,
    End,
    Stretch,
}

/// Main-axis distribution of a box's children.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Justify {
    Start,
    Center,
    End,
    Between,
}

/// Overflow rule of a text leaf; boxes only admit `Clip`.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Overflow {
    Truncate,
    Wrap,
    Clip,
}

/// Flexbox and style attributes admitted on `box`.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Flex {
    pub direction: Direction,
    pub grow: u32,
    pub shrink: u32,
    /// Main-axis base size in cells; `None` is auto (the CSS initial
    /// value), while an explicit `0` is a definite zero basis.
    pub basis: Option<u32>,
    pub gap: u32,
    pub align: Align,
    pub justify: Justify,
    pub w: Option<u32>,
    pub h: Option<u32>,
    pub style: Option<StyleSpec>,
    pub overflow: Overflow,
}

impl Default for Flex {
    fn default() -> Self {
        Self {
            direction: Direction::Row,
            grow: 0,
            shrink: 1,
            basis: None,
            gap: 0,
            align: Align::Stretch,
            justify: Justify::Start,
            w: None,
            h: None,
            style: None,
            overflow: Overflow::Clip,
        }
    }
}

/// A `text` leaf: collapsed content plus style and overflow.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct TextLeaf {
    pub text: String,
    pub style: Option<StyleSpec>,
    pub overflow: Overflow,
}

/// A `component` leaf: registered painter name plus props.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ComponentLeaf {
    pub name: String,
    pub props: Props,
}

/// What an element paints as.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum NodeKind {
    Sheet,
    Box(Flex),
    Text(TextLeaf),
    Component(ComponentLeaf),
}

/// One node of the parsed tree.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Node {
    pub kind: NodeKind,
    pub children: Vec<Node>,
}

/// A parsed sheet: the root `sheet` node.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Sheet {
    pub root: Node,
}
