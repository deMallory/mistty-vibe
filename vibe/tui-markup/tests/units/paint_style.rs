//! The paint pass applies token styles: box fills, glyph inks, inheritance,
//! and the invert swap.

use ratatui::buffer::Buffer;
use ratatui::layout::{Rect, Size};
use ratatui::style::{Color, Modifier, Style};
use tui_markup::{
    lay_out, paint, CheckError, Components, Flex, Node, NodeKind, Overflow, Palette, Props, Sheet,
    StyleSpec, TextLeaf, Token,
};

struct FakeComponents;

impl Components for FakeComponents {
    fn check(&self, _name: &str, _props: &Props) -> Result<(), CheckError> {
        Ok(())
    }

    fn paint(&self, _name: &str, _props: &Props, _rect: Rect, _buf: &mut Buffer) {}
}

/// Every token gets its own ground, so a test can tell which token filled a
/// cell; `Secondary` carries a modifier to prove modifiers reach the buffer.
struct FakePalette;

impl Palette for FakePalette {
    fn resolve(&self, token: Token) -> Style {
        match token {
            Token::Ink => Style::default().fg(Color::Black).bg(Color::White),
            Token::Ground => Style::default().fg(Color::White).bg(Color::Black),
            Token::You => Style::default().fg(Color::Magenta).bg(Color::LightMagenta),
            Token::Secondary => Style::default()
                .fg(Color::Cyan)
                .bg(Color::LightCyan)
                .add_modifier(Modifier::DIM),
            Token::Surface => Style::default().fg(Color::Gray).bg(Color::DarkGray),
        }
    }
}

fn spec(token: Token, invert: bool) -> Option<StyleSpec> {
    Some(StyleSpec { token, invert })
}

fn text_node(text: &str, style: Option<StyleSpec>) -> Node {
    leaf_node(text, style, Overflow::Clip)
}

fn leaf_node(text: &str, style: Option<StyleSpec>, overflow: Overflow) -> Node {
    Node {
        kind: NodeKind::Text(TextLeaf {
            text: text.to_string(),
            style,
            overflow,
        }),
        children: Vec::new(),
    }
}

fn box_node(style: Option<StyleSpec>, w: u32, h: u32, children: Vec<Node>) -> Node {
    Node {
        kind: NodeKind::Box(Flex {
            w: Some(w),
            h: Some(h),
            style,
            ..Flex::default()
        }),
        children,
    }
}

fn sheet_of(children: Vec<Node>) -> Sheet {
    Sheet {
        root: Node {
            kind: NodeKind::Sheet,
            children,
        },
    }
}

/// Lays out `sheet` at `viewport` and paints it into a fresh buffer.
fn render(sheet: &Sheet, viewport: Size) -> Buffer {
    let rects = lay_out(sheet, viewport);
    let mut buf = Buffer::empty(Rect::new(0, 0, viewport.width, viewport.height));
    paint(sheet, &rects, &FakePalette, &FakeComponents, &mut buf);
    buf
}

#[test]
fn a_box_style_fills_the_box_with_the_tokens_ground() {
    let sheet = sheet_of(vec![box_node(
        spec(Token::Surface, false),
        2,
        1,
        Vec::new(),
    )]);
    let buf = render(&sheet, Size::new(2, 1));
    assert_eq!(buf[(0, 0)].symbol(), " ");
    assert_eq!(buf[(0, 0)].bg, Color::DarkGray);
    assert_eq!(buf[(1, 0)].bg, Color::DarkGray);
}

#[test]
fn an_offset_box_paints_at_its_own_cells_only() {
    let sheet = sheet_of(vec![box_node(
        None,
        4,
        1,
        vec![
            box_node(None, 2, 1, Vec::new()),
            box_node(
                spec(Token::Ink, false),
                2,
                1,
                vec![text_node("a", spec(Token::Ink, false))],
            ),
        ],
    )]);
    let buf = render(&sheet, Size::new(4, 1));
    assert_eq!(
        buf[(0, 0)].bg,
        Color::Reset,
        "the fill stays inside its box"
    );
    assert_eq!(
        buf[(1, 0)].bg,
        Color::Reset,
        "the fill stays inside its box"
    );
    assert_eq!(buf[(0, 0)].symbol(), " ");
    assert_eq!(buf[(2, 0)].symbol(), "a", "the text paints at its box's x");
    assert_eq!(buf[(2, 0)].fg, Color::Black);
    assert_eq!(buf[(3, 0)].bg, Color::White);
}

#[test]
fn a_text_style_sets_the_glyph_foreground_to_the_tokens_ink() {
    let sheet = sheet_of(vec![box_node(
        None,
        2,
        1,
        vec![text_node("ab", spec(Token::Ink, false))],
    )]);
    let buf = render(&sheet, Size::new(2, 1));
    assert_eq!(buf[(0, 0)].symbol(), "a");
    assert_eq!(buf[(0, 0)].fg, Color::Black);
    assert_eq!(buf[(0, 0)].bg, Color::White);
}

#[test]
fn a_text_style_keeps_the_palettes_modifiers() {
    let sheet = sheet_of(vec![box_node(
        None,
        2,
        1,
        vec![text_node("a", spec(Token::Secondary, false))],
    )]);
    let buf = render(&sheet, Size::new(2, 1));
    assert_eq!(buf[(0, 0)].fg, Color::Cyan);
    assert!(buf[(0, 0)].modifier.contains(Modifier::DIM));
}

#[test]
fn a_text_inherits_the_enclosing_boxes_fill() {
    let styled = sheet_of(vec![box_node(
        spec(Token::Surface, false),
        2,
        1,
        vec![text_node("ab", None)],
    )]);
    let buf = render(&styled, Size::new(2, 1));
    assert_eq!(buf[(0, 0)].symbol(), "a");
    assert_eq!(
        buf[(0, 0)].fg,
        Color::Reset,
        "an unnamed text keeps the default ink"
    );
    assert_eq!(
        buf[(0, 0)].bg,
        Color::DarkGray,
        "the glyph sits on the box's fill"
    );

    let plain = sheet_of(vec![box_node(None, 2, 1, vec![text_node("ab", None)])]);
    let buf = render(&plain, Size::new(2, 1));
    assert_eq!(buf[(0, 0)].bg, Color::Reset, "no enclosing fill to inherit");
}

#[test]
fn a_text_naming_its_own_token_overrides_the_boxes_fill() {
    let sheet = sheet_of(vec![box_node(
        spec(Token::Surface, false),
        3,
        1,
        vec![text_node("a", spec(Token::You, false))],
    )]);
    let buf = render(&sheet, Size::new(3, 1));
    assert_eq!(buf[(0, 0)].fg, Color::Magenta);
    assert_eq!(buf[(0, 0)].bg, Color::LightMagenta);
    assert_eq!(
        buf[(2, 0)].bg,
        Color::DarkGray,
        "the box fill past the text"
    );
}

#[test]
fn the_innermost_styled_box_wins() {
    let sheet = sheet_of(vec![box_node(
        spec(Token::Surface, false),
        4,
        1,
        vec![box_node(
            spec(Token::Secondary, false),
            2,
            1,
            vec![text_node("a", None)],
        )],
    )]);
    let buf = render(&sheet, Size::new(4, 1));
    assert_eq!(buf[(0, 0)].symbol(), "a");
    assert_eq!(buf[(0, 0)].bg, Color::LightCyan);
    assert_eq!(buf[(3, 0)].bg, Color::DarkGray);
}

#[test]
fn invert_swaps_the_resolved_pair() {
    let sheet = sheet_of(vec![box_node(
        spec(Token::Ink, true),
        2,
        1,
        vec![text_node("ab", spec(Token::Ink, true))],
    )]);
    let buf = render(&sheet, Size::new(2, 1));
    assert_eq!(
        buf[(0, 0)].bg,
        Color::Black,
        "the inverted box fills with the token's ink"
    );
    assert_eq!(
        buf[(0, 0)].fg,
        Color::White,
        "the inverted text inks with the token's ground"
    );
}

#[test]
fn an_inverted_box_fills_past_its_text() {
    let sheet = sheet_of(vec![box_node(
        spec(Token::Ink, true),
        2,
        1,
        vec![text_node("a", None)],
    )]);
    let buf = render(&sheet, Size::new(2, 1));
    assert_eq!(buf[(1, 0)].bg, Color::Black, "no text covers this cell");
}

#[test]
fn a_dropped_wide_glyph_leaves_a_styled_cell() {
    let sheet = sheet_of(vec![box_node(
        None,
        3,
        1,
        vec![leaf_node(
            "a\u{4e16}b",
            spec(Token::Ink, true),
            Overflow::Truncate,
        )],
    )]);
    let buf = render(&sheet, Size::new(3, 1));
    assert_eq!(buf[(0, 0)].symbol(), "a");
    assert_eq!(buf[(1, 0)].bg, Color::Black, "the cut cell keeps the pair");
    assert_eq!(buf[(2, 0)].symbol(), "\u{2026}");
}
