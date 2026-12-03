//! Strict parser: sheet text to node tree with parse-time admission.

use crate::attrs::{apply_box_attrs, apply_text_attrs, attr_list, component_attrs};
use crate::contracts::Components;
use crate::lexer::{lex, Cursor, Tok};
use crate::model::{ComponentLeaf, Node, NodeKind, Sheet, TextLeaf};
use crate::report::{ParseReport, Reason};

/// A sheet is at most 64 KiB.
pub const MAX_SHEET_BYTES: usize = 64 * 1024;
/// A sheet holds at most 256 nodes, root included.
pub const MAX_NODES: usize = 256;
/// A text leaf holds at most 4096 characters.
pub const MAX_TEXT_CHARS: usize = 4096;

/// Parses a sheet strictly; consults `components` to admit component names and props.
pub fn parse(sheet: &str, components: &dyn Components) -> Result<Sheet, ParseReport> {
    // A leading byte-order mark is encoding, not sheet content.
    let sheet = sheet.strip_prefix('\u{FEFF}').unwrap_or(sheet);
    if sheet.len() > MAX_SHEET_BYTES {
        return Err(ParseReport::new(1, Reason::SizeLimit));
    }
    let toks = lex(sheet)?;
    let mut parser = Parser {
        cursor: Cursor::new(&toks),
        nodes: 0,
        components,
    };
    let root = parser.parse_root()?;
    parser.finish()?;
    Ok(Sheet { root })
}

struct Parser<'a> {
    cursor: Cursor<'a>,
    nodes: usize,
    components: &'a dyn Components,
}

impl<'a> Parser<'a> {
    fn parse_root(&mut self) -> Result<Node, ParseReport> {
        self.cursor.skip_ws_text();
        let t = match self.cursor.peek() {
            Some(t) => t,
            None => return Err(ParseReport::new(1, Reason::UnknownElement)),
        };
        if let Tok::Text(_) = &t.tok {
            return Err(ParseReport::new(t.line, Reason::MisplacedText));
        }
        if t.tok != Tok::Open {
            return Err(ParseReport::new(t.line, Reason::UnknownElement));
        }
        let line = t.line;
        self.cursor.next();
        let name = match self.cursor.next() {
            Some(n) => match &n.tok {
                Tok::Name(name) => name.clone(),
                _ => return Err(ParseReport::new(n.line, Reason::UnknownElement)),
            },
            None => return Err(ParseReport::new(line, Reason::UnknownElement)),
        };
        if name != "sheet" {
            return Err(ParseReport::new(line, Reason::UnknownElement));
        }
        self.element("sheet", line)
    }

    fn finish(&mut self) -> Result<(), ParseReport> {
        self.cursor.skip_ws_text();
        match self.cursor.peek() {
            Some(t) => {
                let reason = match &t.tok {
                    Tok::Text(_) => Reason::MisplacedText,
                    _ => Reason::UnknownElement,
                };
                Err(ParseReport::new(t.line, reason))
            }
            None => Ok(()),
        }
    }

    /// Parses one element whose `<name` tokens are already consumed.
    fn element(&mut self, name: &str, line: usize) -> Result<Node, ParseReport> {
        self.nodes += 1;
        if self.nodes > MAX_NODES {
            return Err(ParseReport::new(line, Reason::SizeLimit));
        }
        match name {
            "sheet" => {
                let (pairs, self_closing) = attr_list(&mut self.cursor, line)?;
                if let Some(first) = pairs.first() {
                    return Err(ParseReport::new(first.line, Reason::UnknownAttribute));
                }
                let children = if self_closing {
                    Vec::new()
                } else {
                    self.container_children("sheet", line)?
                };
                Ok(Node {
                    kind: NodeKind::Sheet,
                    children,
                })
            }
            "box" => {
                let (pairs, self_closing) = attr_list(&mut self.cursor, line)?;
                let flex = apply_box_attrs(&pairs)?;
                let children = if self_closing {
                    Vec::new()
                } else {
                    self.container_children("box", line)?
                };
                Ok(Node {
                    kind: NodeKind::Box(flex),
                    children,
                })
            }
            "text" => {
                let (pairs, self_closing) = attr_list(&mut self.cursor, line)?;
                let (style, overflow) = apply_text_attrs(&pairs)?;
                let text = if self_closing {
                    String::new()
                } else {
                    self.leaf_body("text", line, true)?
                };
                if text.chars().count() > MAX_TEXT_CHARS {
                    return Err(ParseReport::new(line, Reason::SizeLimit));
                }
                let kind = NodeKind::Text(TextLeaf {
                    text,
                    style,
                    overflow,
                });
                Ok(Node {
                    kind,
                    children: Vec::new(),
                })
            }
            "component" => {
                let (pairs, self_closing) = attr_list(&mut self.cursor, line)?;
                let (name, props) = component_attrs(self.components, &pairs, line)?;
                if !self_closing {
                    self.leaf_body("component", line, false)?;
                }
                let kind = NodeKind::Component(ComponentLeaf { name, props });
                Ok(Node {
                    kind,
                    children: Vec::new(),
                })
            }
            _ => Err(ParseReport::new(line, Reason::UnknownElement)),
        }
    }

    /// Parses the children of a `sheet` or `box` up to its close tag.
    fn container_children(
        &mut self,
        parent: &str,
        parent_line: usize,
    ) -> Result<Vec<Node>, ParseReport> {
        let mut children = Vec::new();
        loop {
            self.cursor.skip_ws_text();
            let t = match self.cursor.peek() {
                Some(t) => t,
                None => return Err(ParseReport::new(parent_line, Reason::UnknownElement)),
            };
            match &t.tok {
                Tok::CloseOpen => {
                    self.cursor.next();
                    self.expect_close_name(parent, parent_line)?;
                    return Ok(children);
                }
                Tok::Open => {
                    let child_line = t.line;
                    self.cursor.next();
                    let name = match self.cursor.next() {
                        Some(n) => match &n.tok {
                            Tok::Name(name) => name.clone(),
                            _ => return Err(ParseReport::new(n.line, Reason::UnknownElement)),
                        },
                        None => return Err(ParseReport::new(child_line, Reason::UnknownElement)),
                    };
                    match name.as_str() {
                        "box" | "text" | "component" => {
                            children.push(self.element(&name, child_line)?);
                        }
                        _ => return Err(ParseReport::new(child_line, Reason::UnknownElement)),
                    }
                }
                Tok::Text(_) => return Err(ParseReport::new(t.line, Reason::MisplacedText)),
                _ => return Err(ParseReport::new(t.line, Reason::UnknownToken)),
            }
        }
    }

    /// Parses the body of a leaf element up to its close tag.
    fn leaf_body(&mut self, name: &str, line: usize, collect: bool) -> Result<String, ParseReport> {
        let mut raw = String::new();
        loop {
            let t = match self.cursor.peek() {
                Some(t) => t,
                None => return Err(ParseReport::new(line, Reason::UnknownElement)),
            };
            match &t.tok {
                Tok::Text(text) => {
                    if !collect && text.chars().any(|c| !c.is_ascii_whitespace()) {
                        return Err(ParseReport::new(t.line, Reason::MisplacedText));
                    }
                    raw.push_str(text);
                    self.cursor.next();
                }
                Tok::Open => return Err(ParseReport::new(t.line, Reason::UnknownElement)),
                Tok::CloseOpen => {
                    self.cursor.next();
                    self.expect_close_name(name, line)?;
                    return Ok(collapse_ws(&raw));
                }
                _ => return Err(ParseReport::new(t.line, Reason::UnknownToken)),
            }
        }
    }

    /// Consumes `name >` of a close tag, matching the open element.
    fn expect_close_name(&mut self, name: &str, line: usize) -> Result<(), ParseReport> {
        match self.cursor.next() {
            Some(n) => match &n.tok {
                Tok::Name(nm) if nm == name => {}
                _ => return Err(ParseReport::new(n.line, Reason::UnknownElement)),
            },
            None => return Err(ParseReport::new(line, Reason::UnknownElement)),
        }
        match self.cursor.next() {
            Some(c) if c.tok == Tok::Close => Ok(()),
            _ => Err(ParseReport::new(line, Reason::UnknownElement)),
        }
    }
}

/// Trims and collapses a text leaf's whitespace runs to single spaces.
/// Sheet whitespace is ASCII: a non-breaking space is content and survives.
fn collapse_ws(raw: &str) -> String {
    raw.split(|c: char| c.is_ascii_whitespace())
        .filter(|word| !word.is_empty())
        .collect::<Vec<_>>()
        .join(" ")
}
