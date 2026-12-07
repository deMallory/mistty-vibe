//! The pantry's markup stories (MTY-1253): the embedded sheets become pantry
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
    assert_eq!(
        catalog.len(),
        47,
        "the 43 pure sheets plus the banner-cat, braille-grid, copy-wave and markdown-leaf leaves"
    );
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
    assert!(
        ok.sheet.is_some(),
        "banner_cat is admitted: {}",
        ok.description
    );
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
fn copy_wave_admits_its_props_and_rejects_the_rest() {
    assert!(MarkupComponents.check("copy_wave", &Props::new()).is_ok());
    for ms in ["0", "120", "399.5"] {
        let mut props = Props::new();
        props.insert("ms".to_owned(), ms.to_owned());
        assert!(
            MarkupComponents.check("copy_wave", &props).is_ok(),
            "ms={ms} is admitted"
        );
    }
    let mut bad_ms = Props::new();
    bad_ms.insert("ms".to_owned(), "soon".to_owned());
    assert!(
        matches!(
            MarkupComponents.check("copy_wave", &bad_ms),
            Err(CheckError::BadProp { ref prop, .. }) if prop == "ms"
        ),
        "an unparseable ms is a bad prop"
    );
    let mut unknown_prop = Props::new();
    unknown_prop.insert("blur_ms".to_owned(), "16".to_owned());
    assert!(
        matches!(
            MarkupComponents.check("copy_wave", &unknown_prop),
            Err(CheckError::BadProp { ref prop, .. }) if prop == "blur_ms"
        ),
        "blur_ms is not a prop of the leaf"
    );
}

#[test]
fn a_sheet_using_copy_wave_parses_and_a_bad_ms_fails_parse() {
    let ok = story_from_text(
        "wave",
        "<sheet><box direction=\"column\" w=\"64\" h=\"8\"><component name=\"copy_wave\" ms=\"120\"/></box></sheet>",
        &MarkupComponents,
    );
    assert!(
        ok.sheet.is_some(),
        "copy_wave is admitted: {}",
        ok.description
    );
    let bad = story_from_text(
        "wave-bad",
        "<sheet><component name=\"copy_wave\" ms=\"soon\"/></sheet>",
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
fn copy_wave_paint_touches_backgrounds_inside_its_rect_only() {
    let mut props = Props::new();
    props.insert("ms".to_owned(), "120".to_owned());
    let rect = Rect::new(3, 2, 10, 4);
    let mut buf = Buffer::empty(Rect::new(0, 0, 20, 8));
    let before = buf.clone();
    MarkupComponents.paint("copy_wave", &props, rect, &mut buf);
    let mut lit = 0;
    for y in 0..buf.area.height {
        for x in 0..buf.area.width {
            if buf[(x, y)].bg != before[(x, y)].bg {
                assert!(
                    x >= rect.x && x < rect.right() && y >= rect.y && y < rect.bottom(),
                    "a cell changed outside the rect at ({x}, {y})"
                );
                lit += 1;
            }
        }
    }
    assert!(lit > 0, "the wave lights cells inside its rect at ms=120");
}

#[test]
fn markdown_leaf_admits_its_props_and_rejects_the_rest() {
    let mut good = Props::new();
    good.insert("text".to_owned(), "**done** and `Pending`".to_owned());
    assert!(
        MarkupComponents.check("markdown_leaf", &good).is_ok(),
        "a non-empty text is admitted"
    );
    assert!(
        matches!(
            MarkupComponents.check("markdown_leaf", &Props::new()),
            Err(CheckError::BadProp { ref prop, .. }) if prop == "text"
        ),
        "a missing text is a bad prop"
    );
    let mut empty = Props::new();
    empty.insert("text".to_owned(), "".to_owned());
    assert!(
        matches!(
            MarkupComponents.check("markdown_leaf", &empty),
            Err(CheckError::BadProp { ref prop, .. }) if prop == "text"
        ),
        "an empty text is a bad prop"
    );
    let mut unknown_prop = Props::new();
    unknown_prop.insert("text".to_owned(), "hi".to_owned());
    unknown_prop.insert("width".to_owned(), "10".to_owned());
    assert!(
        matches!(
            MarkupComponents.check("markdown_leaf", &unknown_prop),
            Err(CheckError::BadProp { ref prop, .. }) if prop == "width"
        ),
        "an unknown prop is a bad prop"
    );
}

#[test]
fn a_sheet_using_markdown_leaf_parses_and_a_missing_text_fails_parse() {
    let ok = story_from_text(
        "md",
        "<sheet><box direction=\"column\" w=\"64\" h=\"8\"><component name=\"markdown_leaf\" text=\"**done** and `Pending`\"/></box></sheet>",
        &MarkupComponents,
    );
    assert!(
        ok.sheet.is_some(),
        "markdown_leaf is admitted: {}",
        ok.description
    );
    let bad = story_from_text(
        "md-bad",
        "<sheet><component name=\"markdown_leaf\"/></sheet>",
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
fn markdown_leaf_paint_writes_glyphs_inside_its_rect_only() {
    let mut props = Props::new();
    props.insert("text".to_owned(), "**done** and `Pending`".to_owned());
    let rect = Rect::new(3, 2, 10, 4);
    let mut buf = Buffer::empty(Rect::new(0, 0, 20, 8));
    MarkupComponents.paint("markdown_leaf", &props, rect, &mut buf);
    let mut saw_body_glyph = false;
    for y in 0..buf.area.height {
        for x in 0..buf.area.width {
            if buf[(x, y)].symbol() != " " {
                assert!(
                    x >= rect.x && x < rect.right() && y >= rect.y && y < rect.bottom(),
                    "a glyph painted outside the rect at ({x}, {y})"
                );
                if buf[(x, y)].symbol() == "d" {
                    saw_body_glyph = true;
                }
            }
        }
    }
    assert!(
        saw_body_glyph,
        "the rendered body's glyphs land inside the rect"
    );
}

fn braille_props(dots: &str) -> Props {
    let mut props = Props::new();
    props.insert("dots".to_owned(), dots.to_owned());
    props.insert("width".to_owned(), "8".to_owned());
    props.insert("height".to_owned(), "4".to_owned());
    props
}

#[test]
fn braille_grid_admits_its_props_and_rejects_the_rest() {
    assert!(
        MarkupComponents
            .check("braille_grid", &braille_props("0,0 1,1 2,1"))
            .is_ok(),
        "integer pairs with positive width and height are admitted"
    );
    for (key, value) in [
        ("dots", "a,b"),
        ("dots", ""),
        ("width", "0"),
        ("width", "wide"),
        ("height", "-4"),
        ("height", "4.5"),
    ] {
        let mut props = braille_props("0,0");
        props.insert(key.to_owned(), value.to_owned());
        assert!(
            matches!(
                MarkupComponents.check("braille_grid", &props),
                Err(CheckError::BadProp { ref prop, .. }) if prop == key
            ),
            "{key}={value:?} is a bad prop"
        );
    }
    let mut missing = braille_props("0,0");
    missing.remove("dots");
    assert!(
        matches!(
            MarkupComponents.check("braille_grid", &missing),
            Err(CheckError::BadProp { ref prop, .. }) if prop == "dots"
        ),
        "a missing dots is a bad prop"
    );
    let mut unknown_prop = braille_props("0,0");
    unknown_prop.insert("scale".to_owned(), "2".to_owned());
    assert!(
        matches!(
            MarkupComponents.check("braille_grid", &unknown_prop),
            Err(CheckError::BadProp { ref prop, .. }) if prop == "scale"
        ),
        "an unknown prop is a bad prop"
    );
}

#[test]
fn a_sheet_using_braille_grid_parses_and_bad_dots_fail_parse() {
    let ok = story_from_text(
        "braille",
        "<sheet><component name=\"braille_grid\" dots=\"0,0 1,1 2,1\" width=\"8\" height=\"4\"/></sheet>",
        &MarkupComponents,
    );
    assert!(
        ok.sheet.is_some(),
        "braille_grid is admitted: {}",
        ok.description
    );
    let bad = story_from_text(
        "braille-bad",
        "<sheet><component name=\"braille_grid\" dots=\"a,b\" width=\"8\" height=\"4\"/></sheet>",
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
fn braille_grid_paint_writes_glyphs_inside_its_rect_only() {
    let rect = Rect::new(3, 2, 10, 4);
    let mut buf = Buffer::empty(Rect::new(0, 0, 20, 8));
    MarkupComponents.paint(
        "braille_grid",
        &braille_props("0,0 1,1 2,1"),
        rect,
        &mut buf,
    );
    let mut saw_braille = false;
    for y in 0..buf.area.height {
        for x in 0..buf.area.width {
            let symbol = buf[(x, y)].symbol();
            if symbol != " " {
                assert!(
                    x >= rect.x && x < rect.right() && y >= rect.y && y < rect.bottom(),
                    "a glyph painted outside the rect at ({x}, {y})"
                );
                let code = symbol.chars().next().unwrap() as u32;
                if (0x2800..=0x28FF).contains(&code) {
                    saw_braille = true;
                }
            }
        }
    }
    assert!(
        saw_braille,
        "the grid paints braille-range glyphs inside the rect"
    );
}

#[test]
fn braille_grid_one_dot_lands_at_the_rect_origin() {
    let rect = Rect::new(3, 2, 10, 4);
    let mut buf = Buffer::empty(Rect::new(0, 0, 20, 8));
    MarkupComponents.paint("braille_grid", &braille_props("0,0"), rect, &mut buf);
    assert_eq!(
        buf[(rect.x, rect.y)].symbol(),
        "\u{2801}",
        "dot 0,0 is braille dot 1 at the first cell"
    );
}

#[test]
fn braille_grid_dot_order_does_not_change_the_buffer() {
    let rect = Rect::new(3, 2, 10, 4);
    let mut a = Buffer::empty(Rect::new(0, 0, 20, 8));
    let mut b = Buffer::empty(Rect::new(0, 0, 20, 8));
    MarkupComponents.paint("braille_grid", &braille_props("0,0 1,1 2,1"), rect, &mut a);
    MarkupComponents.paint("braille_grid", &braille_props("2,1 0,0 1,1"), rect, &mut b);
    for y in 0..a.area.height {
        for x in 0..a.area.width {
            assert_eq!(
                a[(x, y)].symbol(),
                b[(x, y)].symbol(),
                "the set is the truth at ({x}, {y})"
            );
        }
    }
}

#[test]
fn braille_grid_paint_clips_at_a_small_rect() {
    let rect = Rect::new(3, 2, 4, 1);
    let mut buf = Buffer::empty(Rect::new(0, 0, 20, 8));
    MarkupComponents.paint(
        "braille_grid",
        &braille_props("0,0 1,1 2,1 5,3"),
        rect,
        &mut buf,
    );
    for y in 0..buf.area.height {
        for x in 0..buf.area.width {
            if !(x >= rect.x && x < rect.right() && y >= rect.y && y < rect.bottom())
                && buf[(x, y)].symbol() != " "
            {
                panic!("a glyph painted outside the rect at ({x}, {y})");
            }
        }
    }
    assert_eq!(
        buf[(rect.x, rect.y)].symbol(),
        "\u{2811}",
        "the first grid row still paints; dots 0,0 and 1,1 share cell 0,0 (braille dots 1 and 5)"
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
