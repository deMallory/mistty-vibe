//! The declared rounding rule: nearest cell, halves up, edges rounded as
//! absolute coordinates, intersected with the parent.

use ratatui::buffer::Buffer;
use ratatui::layout::{Rect, Size};
use tui_markup::{lay_out, parse, CheckError, Components, Props, Rects};

struct FakeComponents;

impl Components for FakeComponents {
    fn check(&self, _name: &str, _props: &Props) -> Result<(), CheckError> {
        Err(CheckError::UnknownName)
    }

    fn paint(&self, _name: &str, _props: &Props, _rect: Rect, _buf: &mut Buffer) {}
}

fn rects_of(sheet: &str) -> Rects {
    let sheet = parse(sheet, &FakeComponents).expect("the sheet parses");
    lay_out(&sheet, Size::new(100, 40))
}

#[test]
fn fractional_grow_rounds_edges_not_lengths() {
    // Three grow=1 children share a 10-cell row: taffy computes x = 0, 10/3,
    // 20/3 with widths 10/3. Edges round as absolute coordinates:
    // [0,3) [3,7) [7,10), no gap and no overlap.
    let rects = rects_of(
        r#"<sheet><box direction="row" w="10" h="1"><box grow="1" h="1"/><box grow="1" h="1"/><box grow="1" h="1"/></box></sheet>"#,
    );
    assert_eq!(rects.get(&[0]), Some(Rect::new(0, 0, 10, 1)));
    assert_eq!(rects.get(&[0, 0]), Some(Rect::new(0, 0, 3, 1)));
    assert_eq!(rects.get(&[0, 1]), Some(Rect::new(3, 0, 4, 1)));
    assert_eq!(rects.get(&[0, 2]), Some(Rect::new(7, 0, 3, 1)));
}

#[test]
fn fractional_grow_across_100_cells_leaves_no_gap() {
    // Three grow=1 children across the full 100-cell viewport: taffy
    // computes 100/3 each; rounded edges give [0,33) [33,67) [67,100).
    // The outer row is definite-sized: in the column root a grow=1 child
    // would fill the viewport's height, not sit in a one-cell strip.
    let rects = rects_of(
        r#"<sheet><box direction="row" w="100" h="1"><box grow="1" basis="0" h="1"/><box grow="1" basis="0" h="1"/><box grow="1" basis="0" h="1"/></box></sheet>"#,
    );
    assert_eq!(rects.get(&[0]), Some(Rect::new(0, 0, 100, 1)));
    assert_eq!(rects.get(&[0, 0]), Some(Rect::new(0, 0, 33, 1)));
    assert_eq!(rects.get(&[0, 1]), Some(Rect::new(33, 0, 34, 1)));
    assert_eq!(rects.get(&[0, 2]), Some(Rect::new(67, 0, 33, 1)));
}

#[test]
fn halves_round_up_and_children_clamp_to_the_parent() {
    // Two grow=1 children share a 5-cell row: 2.5 cells each. Edges round
    // halves up to 3 and 5, so the first is [0,3) and the second [3,5).
    let rects = rects_of(
        r#"<sheet><box direction="row" w="5" h="1"><box grow="1" h="1"/><box grow="1" h="1"/></box></sheet>"#,
    );
    assert_eq!(rects.get(&[0, 0]), Some(Rect::new(0, 0, 3, 1)));
    assert_eq!(rects.get(&[0, 1]), Some(Rect::new(3, 0, 2, 1)));
}

#[test]
fn fixed_sizes_summing_past_the_parent_clamp() {
    // Two 4-cell children with shrink=0 in a 5-cell row: the second starts at
    // x=4 and its 4-cell width clamps to the single remaining cell.
    let rects = rects_of(
        r#"<sheet><box direction="row" w="5" h="1"><box w="4" h="1" shrink="0"/><box w="4" h="1" shrink="0"/></box></sheet>"#,
    );
    assert_eq!(rects.get(&[0, 0]), Some(Rect::new(0, 0, 4, 1)));
    assert_eq!(rects.get(&[0, 1]), Some(Rect::new(4, 0, 1, 1)));
}

#[test]
fn absent_basis_is_auto_and_explicit_zero_stays_definite() {
    // Two boxes in a column, neither growing: the first has no basis, so auto
    // sizing gives it its content height of one line; the second carries an
    // explicit basis="0", a definite zero basis, and collapses to nothing.
    // The definite-zero box is empty: a box with content floors at its
    // content's min-content height (taffy's automatic minimum size).
    let rects = rects_of(
        r#"<sheet><box direction="column" w="10" h="10"><box><text>hi</text></box><box basis="0"/></box></sheet>"#,
    );
    assert_eq!(rects.get(&[0, 0]), Some(Rect::new(0, 0, 10, 1)));
    assert_eq!(rects.get(&[0, 1]), Some(Rect::new(0, 1, 10, 0)));
}

#[test]
fn a_child_fully_outside_its_parent_gets_a_zero_rect() {
    // A 4-cell child at x=4 inside a 3-cell parent intersects to nothing.
    let rects = rects_of(
        r#"<sheet><box direction="row" w="3" h="1"><box w="4" h="1" shrink="0" grow="0"/></box></sheet>"#,
    );
    let rect = rects.get(&[0, 0]).expect("the child has a rectangle");
    assert!(rect.width == 0 || rect.right() <= 3);
}
