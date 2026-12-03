//! Attribute admission and value parsing for `box` and `text`.

use crate::contracts::{CheckError, Components};
use crate::lexer::{Cursor, Tok};
use crate::model::{Align, Direction, Flex, Justify, Overflow, Props, StyleSpec, Token};
use crate::report::{ParseReport, Reason};

/// One raw `name="value"` attribute with its line.
pub struct AttrPair {
    pub name: String,
    pub value: String,
    pub line: usize,
}

/// Parses `name="value"` pairs up to the tag's `>` or `/>`.
pub fn attr_list(
    cursor: &mut Cursor,
    tag_line: usize,
) -> Result<(Vec<AttrPair>, bool), ParseReport> {
    let mut pairs: Vec<AttrPair> = Vec::new();
    loop {
        let t = match cursor.peek() {
            Some(t) => t,
            None => return Err(ParseReport::new(tag_line, Reason::UnknownElement)),
        };
        match &t.tok {
            Tok::Close => {
                cursor.next();
                return Ok((pairs, false));
            }
            Tok::SelfClose => {
                cursor.next();
                return Ok((pairs, true));
            }
            Tok::Name(attr) => {
                let attr = attr.clone();
                let attr_line = t.line;
                cursor.next();
                match cursor.next() {
                    Some(e) if e.tok == Tok::Equals => {}
                    _ => return Err(ParseReport::new(attr_line, Reason::UnknownToken)),
                }
                let value = match cursor.next() {
                    Some(v) => match &v.tok {
                        Tok::Value(value) => value.clone(),
                        _ => return Err(ParseReport::new(attr_line, Reason::UnknownToken)),
                    },
                    None => return Err(ParseReport::new(attr_line, Reason::UnknownToken)),
                };
                // The dialect admits each attribute name at most once per
                // element, so a repeated attribute is not an admitted
                // attribute: the finding is `unknown-attribute` at the
                // repeated attribute's own line. `bad-value` would blame a
                // well-formed value, and a silent last-wins would hide the
                // drift the strict parse exists to report.
                if pairs.iter().any(|p| p.name == attr) {
                    return Err(ParseReport::new(attr_line, Reason::UnknownAttribute));
                }
                pairs.push(AttrPair {
                    name: attr,
                    value,
                    line: attr_line,
                });
            }
            _ => return Err(ParseReport::new(t.line, Reason::UnknownToken)),
        }
    }
}

/// Splits a component's attributes into its name and props, admitted by
/// `check`. A `check` failure reports the offending attribute's own line:
/// the `name` attribute for an unknown component, the named prop's attribute
/// for a bad prop. A missing `name` has no attribute to point at, so it
/// reports the tag's open line.
pub fn component_attrs(
    components: &dyn Components,
    pairs: &[AttrPair],
    line: usize,
) -> Result<(String, Props), ParseReport> {
    let mut name: Option<String> = None;
    let mut props = Props::new();
    for pair in pairs {
        if pair.name == "name" {
            name = Some(pair.value.clone());
        } else if pair.name.chars().any(|c| c.is_ascii_uppercase()) {
            return Err(ParseReport::new(pair.line, Reason::UnknownAttribute));
        } else {
            props.insert(pair.name.clone(), pair.value.clone());
        }
    }
    let name = match name {
        Some(name) => name,
        None => return Err(ParseReport::new(line, Reason::BadProp)),
    };
    if let Err(err) = components.check(&name, &props) {
        let line_of = |attr: &str| {
            pairs
                .iter()
                .find(|pair| pair.name == attr)
                .map(|pair| pair.line)
                .unwrap_or(line)
        };
        let (reason, found_line) = match err {
            CheckError::UnknownName => (Reason::UnknownComponent, line_of("name")),
            CheckError::BadProp { prop, .. } => (Reason::BadProp, line_of(&prop)),
        };
        return Err(ParseReport::new(found_line, reason));
    }
    Ok((name, props))
}

/// Admits and parses every attribute of a `box`.
pub fn apply_box_attrs(pairs: &[AttrPair]) -> Result<Flex, ParseReport> {
    let mut flex = Flex::default();
    for pair in pairs {
        match pair.name.as_str() {
            "direction" => flex.direction = parse_enum(&pair.value, pair.line, &DIRECTIONS)?,
            "grow" => flex.grow = parse_cells(&pair.value, pair.line)?,
            "shrink" => flex.shrink = parse_cells(&pair.value, pair.line)?,
            "basis" => flex.basis = Some(parse_cells(&pair.value, pair.line)?),
            "gap" => flex.gap = parse_cells(&pair.value, pair.line)?,
            "align" => flex.align = parse_enum(&pair.value, pair.line, &ALIGNS)?,
            "justify" => flex.justify = parse_enum(&pair.value, pair.line, &JUSTIFIES)?,
            "w" => flex.w = Some(parse_cells(&pair.value, pair.line)?),
            "h" => flex.h = Some(parse_cells(&pair.value, pair.line)?),
            "style" => flex.style = Some(parse_style(&pair.value, pair.line)?),
            "overflow" => {
                flex.overflow = parse_enum(&pair.value, pair.line, &BOX_OVERFLOWS)?;
            }
            _ => return Err(ParseReport::new(pair.line, Reason::UnknownAttribute)),
        }
    }
    Ok(flex)
}

/// Admits and parses every attribute of a `text` leaf.
pub fn apply_text_attrs(pairs: &[AttrPair]) -> Result<(Option<StyleSpec>, Overflow), ParseReport> {
    let mut style = None;
    let mut overflow = Overflow::Truncate;
    for pair in pairs {
        match pair.name.as_str() {
            "style" => style = Some(parse_style(&pair.value, pair.line)?),
            "overflow" => overflow = parse_enum(&pair.value, pair.line, &TEXT_OVERFLOWS)?,
            _ => return Err(ParseReport::new(pair.line, Reason::UnknownAttribute)),
        }
    }
    Ok((style, overflow))
}

const DIRECTIONS: [(&str, Direction); 2] = [("row", Direction::Row), ("column", Direction::Column)];
const ALIGNS: [(&str, Align); 4] = [
    ("start", Align::Start),
    ("center", Align::Center),
    ("end", Align::End),
    ("stretch", Align::Stretch),
];
const JUSTIFIES: [(&str, Justify); 4] = [
    ("start", Justify::Start),
    ("center", Justify::Center),
    ("end", Justify::End),
    ("between", Justify::Between),
];
const TEXT_OVERFLOWS: [(&str, Overflow); 3] = [
    ("truncate", Overflow::Truncate),
    ("wrap", Overflow::Wrap),
    ("clip", Overflow::Clip),
];
const BOX_OVERFLOWS: [(&str, Overflow); 1] = [("clip", Overflow::Clip)];

/// Parses a closed-vocabulary keyword; anything else is a bad value.
fn parse_enum<T: Copy>(value: &str, line: usize, arms: &[(&str, T)]) -> Result<T, ParseReport> {
    arms.iter()
        .find(|(name, _)| *name == value)
        .map(|(_, parsed)| *parsed)
        .ok_or_else(|| ParseReport::new(line, Reason::BadValue))
}

/// Parses a non-negative integer in cells; anything else is a bad value.
fn parse_cells(value: &str, line: usize) -> Result<u32, ParseReport> {
    if !value.is_empty() && value.bytes().all(|b| b.is_ascii_digit()) {
        if let Ok(cells) = value.parse::<u32>() {
            return Ok(cells);
        }
    }
    Err(ParseReport::new(line, Reason::BadValue))
}

/// Parses `style`: one token plus the optional `invert` keyword.
fn parse_style(value: &str, line: usize) -> Result<StyleSpec, ParseReport> {
    let words: Vec<&str> = value
        .split(|c: char| c.is_ascii_whitespace())
        .filter(|word| !word.is_empty())
        .collect();
    if words.iter().any(|word| is_raw_color(word)) {
        return Err(ParseReport::new(line, Reason::RawColor));
    }
    let token = match words.first() {
        Some(&"ink") => Token::Ink,
        Some(&"ground") => Token::Ground,
        Some(&"you") => Token::You,
        Some(&"secondary") => Token::Secondary,
        Some(&"surface") => Token::Surface,
        _ => return Err(ParseReport::new(line, Reason::UnknownToken)),
    };
    let invert = match words.len() {
        1 => false,
        2 if words[1] == "invert" => true,
        _ => return Err(ParseReport::new(line, Reason::UnknownToken)),
    };
    Ok(StyleSpec { token, invert })
}

/// A raw color literal: a hex color or an rgb()/hsl() function.
fn is_raw_color(word: &str) -> bool {
    if let Some(hex) = word.strip_prefix('#') {
        return matches!(hex.len(), 3 | 4 | 6 | 8) && hex.bytes().all(|b| b.is_ascii_hexdigit());
    }
    let lower = word.to_ascii_lowercase();
    ["rgb(", "rgba(", "hsl(", "hsla("]
        .iter()
        .any(|prefix| lower.starts_with(prefix))
}
