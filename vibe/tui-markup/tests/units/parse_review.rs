//! The slice 1 review findings (MTY-715): the five predefined XML entities,
//! ASCII-only sheet whitespace, the leading byte-order mark, attribute-line
//! findings, the duplicate attribute, and the missing content classes
//! (CRLF line endings, multi-line attribute values, non-ASCII text).

use ratatui::buffer::Buffer;
use ratatui::layout::Rect;
use tui_markup::{parse, CheckError, Components, NodeKind, Props, Reason, Sheet, StyleSpec, Token};

struct FakeComponents;

impl Components for FakeComponents {
    fn check(&self, name: &str, props: &Props) -> Result<(), CheckError> {
        if name != "turn_order_board" {
            return Err(CheckError::UnknownName);
        }
        const KNOWN: [&str; 6] = ["pieces", "trails", "gate", "rise", "cursor", "files"];
        for (prop, value) in props {
            if !KNOWN.contains(&prop.as_str()) {
                return Err(CheckError::BadProp {
                    prop: prop.clone(),
                    reason: format!("unknown prop: {prop}"),
                });
            }
            if prop == "rise" {
                match value.parse::<u32>() {
                    Ok(n) if n <= 100 => {}
                    _ => {
                        return Err(CheckError::BadProp {
                            prop: prop.clone(),
                            reason: format!("rise out of range: {value}"),
                        })
                    }
                }
            }
        }
        Ok(())
    }

    fn paint(&self, _name: &str, _props: &Props, _rect: Rect, _buf: &mut Buffer) {}
}

fn assert_reject(sheet: &str, reason: Reason, line: usize) {
    let report = match parse(sheet, &FakeComponents) {
        Ok(_) => panic!("expected a parse failure: {sheet:?}"),
        Err(report) => report,
    };
    assert_eq!(report.reason, reason, "sheet: {sheet:?}");
    assert_eq!(report.line, line, "sheet: {sheet:?}");
}

fn text_of(sheet: &Sheet, index: usize) -> &str {
    match &sheet.root.children[index].kind {
        NodeKind::Text(leaf) => &leaf.text,
        other => panic!("expected a text leaf, got {other:?}"),
    }
}

#[test]
fn the_five_predefined_entities_decode_in_text_and_attribute_values() {
    let sheet = parse(
        "<sheet>\n  <component name=\"turn_order_board\" pieces=\"R@a1 &amp; W@b2\"/>\n  <text>a &amp; b &lt; c &gt; d &quot;e&quot; &apos;f&apos;</text>\n</sheet>",
        &FakeComponents,
    )
    .expect("the five predefined entities decode");
    match &sheet.root.children[0].kind {
        NodeKind::Component(leaf) => {
            assert_eq!(
                leaf.props.get("pieces").map(String::as_str),
                Some("R@a1 & W@b2")
            );
        }
        other => panic!("expected a component leaf, got {other:?}"),
    }
    assert_eq!(text_of(&sheet, 1), "a & b < c > d \"e\" 'f'");
}

#[test]
fn any_other_ampersand_sequence_is_an_unknown_token() {
    assert_reject(
        "<sheet><text>a &nbsp; b</text></sheet>",
        Reason::UnknownToken,
        1,
    );
    assert_reject("<sheet><text>a & b</text></sheet>", Reason::UnknownToken, 1);
    assert_reject("<sheet><text>&amp</text></sheet>", Reason::UnknownToken, 1);
    assert_reject("<sheet><text>&#38;</text></sheet>", Reason::UnknownToken, 1);
    assert_reject(
        "<sheet><box w=\"1 &bogus; 2\"/></sheet>",
        Reason::UnknownToken,
        1,
    );
    assert_reject("<sheet><box w=\"1 & 2\"/></sheet>", Reason::UnknownToken, 1);
}

#[test]
fn a_leading_byte_order_mark_is_stripped() {
    let sheet = parse(
        "\u{FEFF}<sheet>\n  <text>x</text>\n</sheet>",
        &FakeComponents,
    )
    .expect("a leading BOM is encoding, not content");
    assert_eq!(text_of(&sheet, 0), "x");
}

#[test]
fn sheet_whitespace_is_ascii_so_a_non_breaking_space_is_content() {
    let sheet = parse(
        "<sheet>\n  <text>a\u{A0}b</text>\n</sheet>",
        &FakeComponents,
    )
    .expect("NBSP is content, not a separator");
    assert_eq!(text_of(&sheet, 0), "a\u{A0}b");
}

#[test]
fn a_non_breaking_space_only_run_is_misplaced_text() {
    assert_reject(
        "<sheet>\n  \u{A0}\n  <box/>\n</sheet>",
        Reason::MisplacedText,
        2,
    );
}

#[test]
fn crlf_line_endings_parse_and_count_lines() {
    let sheet = parse("<sheet>\r\n  <text>x</text>\r\n</sheet>", &FakeComponents)
        .expect("CRLF line endings parse");
    assert_eq!(text_of(&sheet, 0), "x");
    assert_reject(
        "<sheet>\r\n  <panel/>\r\n</sheet>",
        Reason::UnknownElement,
        2,
    );
    assert_reject(
        "<sheet>\r\n  <box scroll=\"1\"/>\r\n</sheet>",
        Reason::UnknownAttribute,
        2,
    );
}

#[test]
fn a_multi_line_attribute_value_parses() {
    let sheet = parse(
        "<sheet>\n  <text style=\"ink\n    invert\">x</text>\n</sheet>",
        &FakeComponents,
    )
    .expect("an attribute value may span lines");
    match &sheet.root.children[0].kind {
        NodeKind::Text(leaf) => {
            assert_eq!(
                leaf.style,
                Some(StyleSpec {
                    token: Token::Ink,
                    invert: true,
                })
            );
        }
        other => panic!("expected a text leaf, got {other:?}"),
    }
}

#[test]
fn non_ascii_text_parses_verbatim() {
    let sheet = parse(
        "<sheet>\n  <text>café 日本語</text>\n</sheet>",
        &FakeComponents,
    )
    .expect("non-ASCII text parses");
    assert_eq!(text_of(&sheet, 0), "café 日本語");
}

#[test]
fn attribute_findings_report_the_attributes_own_line() {
    assert_reject(
        "<sheet>\n  <component\n    name=\"nope\"/>\n</sheet>",
        Reason::UnknownComponent,
        3,
    );
    assert_reject(
        "<sheet>\n  <component\n    name=\"turn_order_board\"\n    rise=\"200\"/>\n</sheet>",
        Reason::BadProp,
        4,
    );
}

#[test]
fn a_duplicate_attribute_is_rejected_at_its_own_line() {
    assert_reject(
        "<sheet>\n  <box w=\"1\" w=\"2\"/>\n</sheet>",
        Reason::UnknownAttribute,
        2,
    );
    assert_reject(
        "<sheet>\n  <box w=\"1\"\n       w=\"2\"/>\n</sheet>",
        Reason::UnknownAttribute,
        3,
    );
}
