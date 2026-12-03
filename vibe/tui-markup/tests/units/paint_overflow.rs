//! The paint pass renders text leaves with truncate, wrap, and clip.

use ratatui::buffer::Buffer;
use ratatui::layout::{Rect, Size};
use ratatui::style::{Color, Style};
use tui_markup::{
    lay_out, paint, CheckError, Components, Flex, Node, NodeKind, Overflow, Palette, Props, Sheet,
    TextLeaf, Token,
};

struct FakeComponents;

impl Components for FakeComponents {
    fn check(&self, _name: &str, _props: &Props) -> Result<(), CheckError> {
        Ok(())
    }

    fn paint(&self, _name: &str, _props: &Props, _rect: Rect, _buf: &mut Buffer) {}
}

struct FakePalette;

impl Palette for FakePalette {
    fn resolve(&self, token: Token) -> Style {
        let ink = match token {
            Token::Ink => Color::Black,
            Token::Ground => Color::White,
            Token::You => Color::Magenta,
            Token::Secondary => Color::Cyan,
            Token::Surface => Color::Gray,
        };
        Style::default().fg(ink).bg(Color::White)
    }
}

/// A sheet whose root holds one box of `w`x`h` cells containing one text leaf.
fn sheet_with_text(text: &str, overflow: Overflow, w: u32, h: u32) -> Sheet {
    let text_leaf = Node {
        kind: NodeKind::Text(TextLeaf {
            text: text.to_string(),
            style: None,
            overflow,
        }),
        children: Vec::new(),
    };
    let box_node = Node {
        kind: NodeKind::Box(Flex {
            w: Some(w),
            h: Some(h),
            ..Flex::default()
        }),
        children: vec![text_leaf],
    };
    Sheet {
        root: Node {
            kind: NodeKind::Sheet,
            children: vec![box_node],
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

/// The symbols of row `y`, one per cell.
fn row(buf: &Buffer, y: u16, width: u16) -> String {
    (0..width).map(|x| buf[(x, y)].symbol()).collect()
}

#[test]
fn truncate_writes_the_ellipsis_in_the_last_cell() {
    let buf = render(
        &sheet_with_text("hello world", Overflow::Truncate, 10, 1),
        Size::new(10, 1),
    );
    assert_eq!(row(&buf, 0, 10), "hello wor\u{2026}");
}

#[test]
fn truncate_writes_no_ellipsis_when_the_text_fits() {
    let buf = render(
        &sheet_with_text("hello", Overflow::Truncate, 10, 1),
        Size::new(10, 1),
    );
    assert_eq!(row(&buf, 0, 10), "hello     ");
    let exact = render(
        &sheet_with_text("hello", Overflow::Truncate, 5, 1),
        Size::new(5, 1),
    );
    assert_eq!(row(&exact, 0, 5), "hello");
}

#[test]
fn truncate_moves_a_double_width_glyph_whole() {
    let buf = render(
        &sheet_with_text("a\u{4e16}b", Overflow::Truncate, 3, 1),
        Size::new(3, 1),
    );
    assert_eq!(row(&buf, 0, 3), "a \u{2026}");
}

#[test]
fn wrap_breaks_at_word_boundaries() {
    let buf = render(
        &sheet_with_text("aaa bbb ccc", Overflow::Wrap, 7, 3),
        Size::new(7, 3),
    );
    assert_eq!(row(&buf, 0, 7), "aaa bbb");
    assert_eq!(row(&buf, 1, 7), "ccc    ");
    assert_eq!(row(&buf, 2, 7), "       ");
}

#[test]
fn wrap_breaks_a_word_wider_than_the_line_at_cluster_boundaries() {
    let buf = render(
        &sheet_with_text("abcdefgh", Overflow::Wrap, 4, 3),
        Size::new(4, 3),
    );
    assert_eq!(row(&buf, 0, 4), "abcd");
    assert_eq!(row(&buf, 1, 4), "efgh");
    assert_eq!(row(&buf, 2, 4), "    ");
}

#[test]
fn wrap_clips_lines_beyond_the_rectangle_height() {
    let buf = render(
        &sheet_with_text("aaa bbb ccc ddd", Overflow::Wrap, 4, 2),
        Size::new(4, 4),
    );
    assert_eq!(row(&buf, 0, 4), "aaa ");
    assert_eq!(row(&buf, 1, 4), "bbb ");
    assert_eq!(row(&buf, 2, 4), "    ");
}

#[test]
fn wrap_never_splits_a_grapheme_cluster() {
    let buf = render(
        &sheet_with_text("xe\u{301}", Overflow::Wrap, 1, 2),
        Size::new(1, 2),
    );
    assert_eq!(buf[(0, 0)].symbol(), "x");
    assert_eq!(buf[(0, 1)].symbol(), "e\u{301}");
}

#[test]
fn wrap_moves_a_double_width_glyph_whole() {
    let buf = render(
        &sheet_with_text("a\u{4e16}b", Overflow::Wrap, 2, 2),
        Size::new(2, 2),
    );
    assert_eq!(buf[(0, 0)].symbol(), "a");
    assert_eq!(buf[(1, 0)].symbol(), " ");
    assert_eq!(buf[(0, 1)].symbol(), "\u{4e16}");
    assert_eq!(buf[(1, 1)].symbol(), "");
}

#[test]
fn clip_cuts_without_an_ellipsis() {
    let buf = render(
        &sheet_with_text("hello world", Overflow::Clip, 5, 1),
        Size::new(8, 1),
    );
    assert_eq!(row(&buf, 0, 8), "hello   ");
}
