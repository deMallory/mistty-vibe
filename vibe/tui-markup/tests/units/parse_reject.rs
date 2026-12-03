//! Each violation class is rejected with its reason and line.

use ratatui::buffer::Buffer;
use ratatui::layout::Rect;
use tui_markup::{parse, CheckError, Components, Props, Reason};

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
    assert_eq!(report.file, "<sheet>");
}

#[test]
fn unknown_element_is_rejected() {
    assert_reject("<sheet>\n  <panel/>\n</sheet>", Reason::UnknownElement, 2);
    assert_reject("<panel/>", Reason::UnknownElement, 1);
    assert_reject("<sheet>\n  <box>\n</sheet>", Reason::UnknownElement, 3);
    assert_reject(
        "<sheet><text>a<b/></text></sheet>",
        Reason::UnknownElement,
        1,
    );
    assert_reject("<sheet/><sheet/>", Reason::UnknownElement, 1);
}

#[test]
fn unknown_attribute_is_rejected() {
    assert_reject(
        "<sheet>\n  <box scroll=\"1\"/>\n</sheet>",
        Reason::UnknownAttribute,
        2,
    );
    assert_reject("<sheet w=\"80\"/>", Reason::UnknownAttribute, 1);
    assert_reject(
        "<sheet>\n  <component name=\"turn_order_board\" Pieces=\"R@a1\"/>\n</sheet>",
        Reason::UnknownAttribute,
        2,
    );
}

#[test]
fn unknown_token_is_rejected() {
    assert_reject(
        "<sheet>\n  <box style=\"crimson\"/>\n</sheet>",
        Reason::UnknownToken,
        2,
    );
    assert_reject("<sheet><!-- a comment --></sheet>", Reason::UnknownToken, 1);
    assert_reject(
        "<sheet>\n  <box style=\"ink ground\"/>\n</sheet>",
        Reason::UnknownToken,
        2,
    );
    assert_reject("<sheet>\n  <box w=12/>\n</sheet>", Reason::UnknownToken, 2);
}

#[test]
fn raw_color_is_rejected() {
    assert_reject(
        "<sheet>\n  <text style=\"#EFE3C6\">x</text>\n</sheet>",
        Reason::RawColor,
        2,
    );
    assert_reject(
        "<sheet>\n  <box style=\"ink #fff\"/>\n</sheet>",
        Reason::RawColor,
        2,
    );
    assert_reject(
        "<sheet>\n  <box style=\"rgb(1, 2, 3)\"/>\n</sheet>",
        Reason::RawColor,
        2,
    );
}

#[test]
fn unknown_component_is_rejected() {
    assert_reject(
        "<sheet>\n  <component name=\"nope\"/>\n</sheet>",
        Reason::UnknownComponent,
        2,
    );
    assert_reject(
        "<sheet>\n  <component name=\"nope\" rise=\"1\"/>\n</sheet>",
        Reason::UnknownComponent,
        2,
    );
}

#[test]
fn bad_prop_is_rejected() {
    assert_reject(
        "<sheet>\n  <component name=\"turn_order_board\" rise=\"200\"/>\n</sheet>",
        Reason::BadProp,
        2,
    );
    assert_reject(
        "<sheet>\n  <component name=\"turn_order_board\" bogus=\"1\"/>\n</sheet>",
        Reason::BadProp,
        2,
    );
    assert_reject(
        "<sheet>\n  <component pieces=\"R@a1\"/>\n</sheet>",
        Reason::BadProp,
        2,
    );
}

#[test]
fn bad_value_is_rejected() {
    assert_reject(
        "<sheet>\n  <box w=\"12px\"/>\n</sheet>",
        Reason::BadValue,
        2,
    );
    assert_reject("<sheet>\n  <box w=\"-1\"/>\n</sheet>", Reason::BadValue, 2);
    assert_reject(
        "<sheet>\n  <box direction=\"diagonal\"/>\n</sheet>",
        Reason::BadValue,
        2,
    );
    assert_reject(
        "<sheet>\n  <box overflow=\"wrap\"/>\n</sheet>",
        Reason::BadValue,
        2,
    );
}

#[test]
fn misplaced_text_is_rejected() {
    assert_reject(
        "<sheet>\n  hello\n  <box/>\n</sheet>",
        Reason::MisplacedText,
        2,
    );
    assert_reject("hello<sheet/>", Reason::MisplacedText, 1);
    assert_reject("<sheet/> trailing", Reason::MisplacedText, 1);
    assert_reject(
        "<sheet>\n  <component name=\"turn_order_board\">text</component>\n</sheet>",
        Reason::MisplacedText,
        2,
    );
}

#[test]
fn size_limit_is_rejected() {
    let mut sheet = String::from("<sheet>\n");
    for _ in 0..257 {
        sheet.push_str("  <box/>\n");
    }
    sheet.push_str("</sheet>");
    assert_reject(&sheet, Reason::SizeLimit, 257);

    let long_text = format!("<sheet><text>{}</text></sheet>", "a".repeat(4097));
    assert_reject(&long_text, Reason::SizeLimit, 1);

    let big_sheet = format!("<sheet>{}</sheet>", " ".repeat(64 * 1024));
    assert_reject(&big_sheet, Reason::SizeLimit, 1);
}

#[test]
fn bounds_are_admitted_at_the_limit() {
    let mut sheet = String::from("<sheet>\n");
    for _ in 0..255 {
        sheet.push_str("  <box/>\n");
    }
    sheet.push_str("</sheet>");
    assert!(parse(&sheet, &FakeComponents).is_ok());

    let text = format!("<sheet><text>{}</text></sheet>", "a".repeat(4096));
    assert!(parse(&text, &FakeComponents).is_ok());

    let exact = format!("<sheet>{}</sheet>", " ".repeat(64 * 1024 - 15));
    assert!(parse(&exact, &FakeComponents).is_ok());
}

#[test]
fn empty_sheet_parses() {
    let sheet = parse("<sheet/>", &FakeComponents).expect("an empty sheet parses");
    assert_eq!(sheet.root.kind, tui_markup::NodeKind::Sheet);
    assert!(sheet.root.children.is_empty());
}
