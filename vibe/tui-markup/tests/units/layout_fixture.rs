//! The reference fixture lays out to literal cell rectangles at 100x40.

use ratatui::buffer::Buffer;
use ratatui::layout::{Rect, Size};
use tui_markup::{lay_out, parse, CheckError, Components, Props, Rects};

const FIXTURE: &str = include_str!("../fixtures/reference.sheet.html");
const VIEWPORT: Size = Size::new(100, 40);

struct FakeComponents;

impl Components for FakeComponents {
    fn check(&self, name: &str, _props: &Props) -> Result<(), CheckError> {
        if name == "turn_order_board" {
            Ok(())
        } else {
            Err(CheckError::UnknownName)
        }
    }

    fn paint(&self, _name: &str, _props: &Props, _rect: Rect, _buf: &mut Buffer) {}
}

fn fixture_rects() -> Rects {
    let sheet = parse(FIXTURE, &FakeComponents).expect("the reference fixture parses");
    lay_out(&sheet, VIEWPORT)
}

#[test]
fn reference_fixture_rects_at_100x40() {
    let rects = fixture_rects();
    let expected: &[(&[usize], Rect)] = &[
        (&[], Rect::new(0, 0, 100, 40)),
        (&[0], Rect::new(0, 0, 80, 40)),
        (&[0, 0], Rect::new(0, 0, 80, 3)),
        (&[0, 0, 0], Rect::new(0, 1, 10, 1)),
        (&[0, 0, 1], Rect::new(71, 1, 9, 1)),
        (&[0, 1], Rect::new(0, 4, 80, 29)),
        (&[0, 1, 0], Rect::new(0, 4, 29, 22)),
        (&[0, 1, 0, 0], Rect::new(0, 4, 29, 22)),
        (&[0, 1, 1], Rect::new(31, 4, 49, 8)),
        (&[0, 1, 1, 0], Rect::new(31, 4, 49, 2)),
        (&[0, 1, 1, 1], Rect::new(31, 7, 49, 1)),
        (&[0, 1, 1, 2], Rect::new(31, 9, 49, 1)),
        (&[0, 1, 1, 3], Rect::new(31, 11, 49, 1)),
        (&[0, 2], Rect::new(0, 34, 80, 1)),
        (&[0, 2, 0], Rect::new(39, 34, 3, 1)),
        (&[0, 3], Rect::new(0, 36, 80, 1)),
        (&[0, 3, 0], Rect::new(74, 36, 6, 1)),
        (&[0, 4], Rect::new(0, 38, 4, 2)),
    ];
    for (path, rect) in expected {
        assert_eq!(rects.get(path), Some(*rect), "node at path {path:?}");
    }
    assert_eq!(rects.iter().count(), expected.len());
}

#[test]
fn centered_text_position_rounds_halves_up() {
    // The "you" row centers a 3-cell text in 80 cells: taffy computes x=38.5,
    // which rounds up to 39.
    let rects = fixture_rects();
    assert_eq!(rects.get(&[0, 2, 0]), Some(Rect::new(39, 34, 3, 1)));
}
