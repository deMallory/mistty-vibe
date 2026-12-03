//! The three-state disclosure: cycle order, the `expanded`-set encoding, and the preview cut.

use std::collections::HashSet;

use vibe_rs::server::BodyLine;
use vibe_rs::transcript::fold::{
    outgrows_preview, peek, preview_key, Disclosure, ELLIPSIS, PREVIEW_HEAD, PREVIEW_MAX,
    PREVIEW_TAIL,
};

fn body(rows: usize) -> Vec<BodyLine> {
    (0..rows)
        .map(|i| BodyLine::from(format!("line-{i:02}")))
        .collect()
}

#[test]
fn a_long_body_cycles_collapsed_preview_expanded() {
    let peek_cut = true;
    assert_eq!(Disclosure::Collapsed.cycle(peek_cut), Disclosure::Preview);
    assert_eq!(Disclosure::Preview.cycle(peek_cut), Disclosure::Expanded);
    assert_eq!(Disclosure::Expanded.cycle(peek_cut), Disclosure::Collapsed);
}

#[test]
fn a_short_body_skips_the_preview() {
    let peek_cut = false;
    assert_eq!(Disclosure::Collapsed.cycle(peek_cut), Disclosure::Expanded);
    assert_eq!(Disclosure::Expanded.cycle(peek_cut), Disclosure::Collapsed);
}

#[test]
fn apply_and_of_round_trip_through_one_set() {
    let mut expanded = HashSet::new();
    let id = "effect-1";
    Disclosure::Preview.apply(&mut expanded, id);
    assert_eq!(Disclosure::of(&expanded, id), Disclosure::Preview);
    assert!(!expanded.contains(id));
    assert!(expanded.contains(&preview_key(id)));
    Disclosure::Expanded.apply(&mut expanded, id);
    assert_eq!(Disclosure::of(&expanded, id), Disclosure::Expanded);
    assert!(!expanded.contains(&preview_key(id)));
    Disclosure::Collapsed.apply(&mut expanded, id);
    assert_eq!(Disclosure::of(&expanded, id), Disclosure::Collapsed);
    assert!(expanded.is_empty());
}

#[test]
fn markers_use_theme_glyphs() {
    assert_eq!(Disclosure::Collapsed.marker(), "⏵");
    assert_eq!(Disclosure::Preview.marker(), ELLIPSIS);
    assert_eq!(Disclosure::Expanded.marker(), "⏷");
}

#[test]
fn the_preview_boundary_is_eight_rows() {
    assert!(!outgrows_preview(&body(PREVIEW_MAX)));
    assert!(outgrows_preview(&body(PREVIEW_MAX + 1)));
}

#[test]
fn peek_cuts_head_ellipsis_tail() {
    let full = body(PREVIEW_MAX + 5);
    let cut = peek(&full);
    assert_eq!(cut.len(), PREVIEW_HEAD + 1 + PREVIEW_TAIL);
    assert_eq!(cut[..PREVIEW_HEAD], full[..PREVIEW_HEAD]);
    assert_eq!(cut[PREVIEW_HEAD].text, ELLIPSIS);
    assert_eq!(
        cut[PREVIEW_HEAD + 1..],
        full[full.len() - PREVIEW_TAIL..]
    );
}

#[test]
fn a_short_body_peeks_to_itself() {
    let short = body(PREVIEW_MAX);
    assert_eq!(peek(&short), short);
}
