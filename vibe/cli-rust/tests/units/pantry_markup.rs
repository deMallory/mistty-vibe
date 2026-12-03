//! The pantry's markup stories : the embedded sheets become pantry
//! entries, a parse failure keeps its entry without painting a filesystem
//! path, and the render blits at the area's offset.

use ratatui::buffer::Buffer;
use ratatui::layout::Rect;
use tui_markup::{CheckError, Components, Props};
use vibe_rs::ui::pantry::markup::{render, story_from_text};
use vibe_rs::ui::pantry::{stories, MarkupComponents, MarkupPalette};

#[test]
fn every_embedded_sheet_parses_into_a_story() {
    let catalog = stories();
    assert_eq!(catalog.len(), 44, "the 43 pure sheets plus the banner-cat leaf port");
    for story in &catalog {
        assert!(
            story.name.starts_with("sheet:"),
            "the story name is sheet plus the stem: {}",
            story.name
        );
        assert!(
            story.sheet.is_some(),
            "the pure sheet parses: {} ({})",
            story.name,
            story.description
        );
    }
}

#[test]
fn a_sheet_that_fails_parse_keeps_its_entry_without_a_path() {
    let story = story_from_text(
        "bad",
        "<sheet><box style=\"#EFE3C6\"/></sheet>",
        &MarkupComponents,
    );
    assert_eq!(story.name, "sheet:bad");
    assert!(story.sheet.is_none(), "a failed sheet renders nothing");
    assert!(
        story.description.contains("raw-color"),
        "the failure text is the description: {}",
        story.description
    );
    assert!(
        story.description.contains("sheet:bad"),
        "the failure names the story, not a file: {}",
        story.description
    );
    assert!(
        !story.description.contains('/') && !story.description.contains(".html"),
        "no filesystem path is painted: {}",
        story.description
    );
}

#[test]
fn a_component_leaf_is_rejected_until_its_component_ports() {
    let story = story_from_text(
        "with-component",
        "<sheet><component name=\"al_sphere\"/></sheet>",
        &MarkupComponents,
    );
    assert!(story.sheet.is_none());
    assert!(
        story.description.contains("unknown-component"),
        "al_sphere is not an admitted component: {}",
        story.description
    );
}

#[test]
fn render_blits_the_sheet_at_the_area_offset() {
    let story = story_from_text("tiny", "<sheet><text>Hi</text></sheet>", &MarkupComponents);
    let sheet = story.sheet.expect("the tiny sheet parses");
    let area = Rect::new(7, 5, 20, 3);
    let mut buf = Buffer::empty(Rect::new(0, 0, area.x + area.width, area.y + area.height));
    render(&sheet, area, &MarkupPalette, &MarkupComponents, &mut buf);

    assert_eq!(
        buf[(7, 5)].symbol(),
        "H",
        "the text opens at the area's origin, not the buffer's"
    );
    let outside = (0..buf.area.height)
        .flat_map(|y| (0..buf.area.width).map(move |x| (x, y)))
        .filter(|&(x, y)| {
            x < area.x || x >= area.x + area.width || y < area.y || y >= area.y + area.height
        })
        .filter(|&(x, y)| buf[(x, y)].symbol() != " ")
        .count();
    assert_eq!(outside, 0, "nothing paints outside the pantry pane");
}

#[test]
fn banner_cat_admits_its_props_and_rejects_the_rest() {
    assert!(MarkupComponents.check("banner_cat", &Props::new()).is_ok());
    for variant in ["lechat", "lechonk"] {
        let mut props = Props::new();
        props.insert("variant".to_owned(), variant.to_owned());
        assert!(
            MarkupComponents.check("banner_cat", &props).is_ok(),
            "variant={variant} is admitted"
        );
    }
    let mut bad_variant = Props::new();
    bad_variant.insert("variant".to_owned(), "siamese".to_owned());
    assert_eq!(
        MarkupComponents.check("banner_cat", &bad_variant),
        Err(CheckError::BadProp {
            prop: "variant".to_owned(),
            reason: "unknown variant: siamese".to_owned(),
        })
    );
    let mut unknown_prop = Props::new();
    unknown_prop.insert("label".to_owned(), "hi".to_owned());
    assert!(
        matches!(
            MarkupComponents.check("banner_cat", &unknown_prop),
            Err(CheckError::BadProp { ref prop, .. }) if prop == "label"
        ),
        "an unknown prop is a bad prop"
    );
    assert_eq!(
        MarkupComponents.check("al_sphere", &Props::new()),
        Err(CheckError::UnknownName)
    );
}

#[test]
fn a_sheet_using_banner_cat_parses_and_a_bad_prop_fails_parse() {
    let ok = story_from_text(
        "cat",
        "<sheet><box direction=\"column\" w=\"64\" h=\"8\"><component name=\"banner_cat\" variant=\"lechonk\"/></box></sheet>",
        &MarkupComponents,
    );
    assert!(ok.sheet.is_some(), "banner_cat is admitted: {}", ok.description);
    let bad = story_from_text(
        "cat-bad",
        "<sheet><component name=\"banner_cat\" variant=\"siamese\"/></sheet>",
        &MarkupComponents,
    );
    assert!(bad.sheet.is_none());
    assert!(
        bad.description.contains("bad-prop"),
        "the report names bad-prop: {}",
        bad.description
    );
}

#[test]
fn banner_cat_paint_writes_glyphs_inside_its_rect_only() {
    let mut props = Props::new();
    props.insert("variant".to_owned(), "lechonk".to_owned());
    let rect = Rect::new(3, 2, 10, 4);
    let mut buf = Buffer::empty(Rect::new(0, 0, 20, 8));
    MarkupComponents.paint("banner_cat", &props, rect, &mut buf);
    let mut painted = 0;
    for y in 0..buf.area.height {
        for x in 0..buf.area.width {
            if buf[(x, y)].symbol() != " " {
                assert!(
                    x >= rect.x && x < rect.right() && y >= rect.y && y < rect.bottom(),
                    "a glyph painted outside the rect at ({x}, {y})"
                );
                painted += 1;
            }
        }
    }
    assert!(painted > 0, "the cat paints its braille glyphs");
}
