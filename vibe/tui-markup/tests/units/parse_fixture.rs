//! The reference fixture parses to the expected node tree.

use ratatui::buffer::Buffer;
use ratatui::layout::Rect;
use ratatui::style::{Color, Style};
use tui_markup::{
    parse, Align, CheckError, ComponentLeaf, Components, Direction, Flex, Justify, Node, NodeKind,
    Overflow, Palette, Props, Sheet, StyleSpec, TextLeaf, Token,
};

const FIXTURE: &str = include_str!("../fixtures/reference.sheet.html");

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

struct FakePalette;

impl Palette for FakePalette {
    fn resolve(&self, token: Token) -> Style {
        let color = match token {
            Token::Ink => Color::Black,
            Token::Ground => Color::White,
            Token::You => Color::Magenta,
            Token::Secondary => Color::Cyan,
            Token::Surface => Color::Gray,
        };
        Style::default().fg(color)
    }
}

fn styled(token: Token) -> Option<StyleSpec> {
    Some(StyleSpec {
        token,
        invert: false,
    })
}

fn inverted(token: Token) -> Option<StyleSpec> {
    Some(StyleSpec {
        token,
        invert: true,
    })
}

fn text_leaf(text: &str, style: Option<StyleSpec>, overflow: Overflow) -> Node {
    Node {
        kind: NodeKind::Text(TextLeaf {
            text: text.to_string(),
            style,
            overflow,
        }),
        children: Vec::new(),
    }
}

fn component_leaf(props: &[(&str, &str)]) -> Node {
    Node {
        kind: NodeKind::Component(ComponentLeaf {
            name: "turn_order_board".to_string(),
            props: props
                .iter()
                .map(|(k, v)| (k.to_string(), v.to_string()))
                .collect(),
        }),
        children: Vec::new(),
    }
}

fn box_node(flex: Flex, children: Vec<Node>) -> Node {
    Node {
        kind: NodeKind::Box(flex),
        children,
    }
}

#[test]
fn reference_fixture_parses_to_the_expected_tree() {
    let sheet = parse(FIXTURE, &FakeComponents).expect("the reference fixture parses");
    let expected = Sheet {
        root: Node {
            kind: NodeKind::Sheet,
            children: vec![box_node(
                Flex {
                    direction: Direction::Column,
                    grow: 1,
                    shrink: 1,
                    basis: Some(0),
                    gap: 1,
                    align: Align::Stretch,
                    justify: Justify::Start,
                    w: Some(80),
                    h: Some(40),
                    style: styled(Token::Ground),
                    overflow: Overflow::Clip,
                },
                vec![
                    box_node(
                        Flex {
                            direction: Direction::Row,
                            shrink: 0,
                            align: Align::Center,
                            justify: Justify::Between,
                            h: Some(3),
                            style: inverted(Token::Ink),
                            ..Flex::default()
                        },
                        vec![
                            text_leaf("Turn Order", styled(Token::Ink), Overflow::Truncate),
                            text_leaf("gate held", styled(Token::Secondary), Overflow::Clip),
                        ],
                    ),
                    box_node(
                        Flex {
                            direction: Direction::Row,
                            grow: 1,
                            gap: 2,
                            align: Align::Start,
                            ..Flex::default()
                        },
                        vec![
                            box_node(
                                Flex {
                                    w: Some(29),
                                    h: Some(22),
                                    style: styled(Token::Surface),
                                    overflow: Overflow::Clip,
                                    ..Flex::default()
                                },
                                vec![component_leaf(&[
                                    ("pieces", "R@a1 W@b2 S?c3"),
                                    ("trails", "d4 e5"),
                                    ("gate", "held"),
                                    ("rise", "42"),
                                    ("cursor", "f6"),
                                    ("files", "a b c d e f g"),
                                ])],
                            ),
                            box_node(
                                Flex {
                                    direction: Direction::Column,
                                    grow: 1,
                                    basis: Some(12),
                                    gap: 1,
                                    w: Some(40),
                                    ..Flex::default()
                                },
                                vec![
                                    text_leaf(
                                        "A wrapped line of copy that breaks at word boundaries inside its rectangle.",
                                        None,
                                        Overflow::Wrap,
                                    ),
                                    text_leaf(
                                        "A truncated line of copy that runs past its rectangle and ends with an ellipsis.",
                                        None,
                                        Overflow::Truncate,
                                    ),
                                    text_leaf(
                                        "Plain copy with collapsed whitespace.",
                                        None,
                                        Overflow::Truncate,
                                    ),
                                    text_leaf("", None, Overflow::Truncate),
                                ],
                            ),
                        ],
                    ),
                    box_node(
                        Flex {
                            direction: Direction::Row,
                            justify: Justify::Center,
                            align: Align::End,
                            h: Some(1),
                            ..Flex::default()
                        },
                        vec![text_leaf("you", styled(Token::You), Overflow::Truncate)],
                    ),
                    box_node(
                        Flex {
                            direction: Direction::Row,
                            justify: Justify::End,
                            h: Some(1),
                            ..Flex::default()
                        },
                        vec![text_leaf("footer", styled(Token::Ink), Overflow::Truncate)],
                    ),
                    box_node(
                        Flex {
                            w: Some(4),
                            h: Some(2),
                            style: styled(Token::Surface),
                            ..Flex::default()
                        },
                        Vec::new(),
                    ),
                ],
            )],
        },
    };
    assert_eq!(sheet, expected);
}

#[test]
fn palette_resolves_every_token() {
    let palette = FakePalette;
    let tokens = [
        Token::Ink,
        Token::Ground,
        Token::You,
        Token::Secondary,
        Token::Surface,
    ];
    let styles: Vec<Style> = tokens.iter().map(|token| palette.resolve(*token)).collect();
    for (i, a) in styles.iter().enumerate() {
        for b in &styles[i + 1..] {
            assert_ne!(a, b);
        }
    }
}
