//! Strict lexer for the sheet dialect: tags, attributes, quoted values, text
//! runs, and the five predefined XML entities. Sheet whitespace is ASCII.

use crate::report::{ParseReport, Reason};

/// One lexical token.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Tok {
    Open,
    Name(String),
    Equals,
    Value(String),
    Close,
    SelfClose,
    CloseOpen,
    Text(String),
}

/// A token with the 1-based line where it starts.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Spanned {
    pub line: usize,
    pub tok: Tok,
}

/// A cursor over the lexed tokens.
pub struct Cursor<'a> {
    toks: &'a [Spanned],
    pos: usize,
}

impl<'a> Cursor<'a> {
    pub fn new(toks: &'a [Spanned]) -> Self {
        Self { toks, pos: 0 }
    }

    pub fn peek(&self) -> Option<&'a Spanned> {
        self.toks.get(self.pos)
    }

    pub fn next(&mut self) -> Option<&'a Spanned> {
        let tok = self.toks.get(self.pos);
        if tok.is_some() {
            self.pos += 1;
        }
        tok
    }

    /// Skips whitespace-only text runs; sheet whitespace is ASCII, so a run
    /// holding a non-breaking space is content, not a separator.
    pub fn skip_ws_text(&mut self) {
        while let Some(t) = self.peek() {
            match &t.tok {
                Tok::Text(s) if s.chars().all(|c| c.is_ascii_whitespace()) => self.pos += 1,
                _ => break,
            }
        }
    }
}

enum State {
    Content,
    Tag,
}

/// Lexes the whole sheet; syntax surprises are `unknown-token` reports.
pub fn lex(sheet: &str) -> Result<Vec<Spanned>, ParseReport> {
    let chars: Vec<char> = sheet.chars().collect();
    let mut out = Vec::new();
    let mut i = 0;
    let mut line = 1;
    let mut state = State::Content;
    while i < chars.len() {
        match state {
            State::Content => {
                if chars[i] == '<' {
                    match chars.get(i + 1) {
                        Some('/') => {
                            i += 2;
                            let name = lex_name(&chars, &mut i, line)?;
                            out.push(Spanned {
                                line,
                                tok: Tok::CloseOpen,
                            });
                            out.push(Spanned {
                                line,
                                tok: Tok::Name(name),
                            });
                            skip_ws(&chars, &mut i, &mut line);
                            expect(&chars, &mut i, '>', line)?;
                            out.push(Spanned {
                                line,
                                tok: Tok::Close,
                            });
                        }
                        Some('!') | Some('?') => {
                            return Err(ParseReport::new(line, Reason::UnknownToken));
                        }
                        Some(c) if is_name_start(*c) => {
                            out.push(Spanned {
                                line,
                                tok: Tok::Open,
                            });
                            i += 1;
                            let name = lex_name(&chars, &mut i, line)?;
                            out.push(Spanned {
                                line,
                                tok: Tok::Name(name),
                            });
                            state = State::Tag;
                        }
                        _ => return Err(ParseReport::new(line, Reason::UnknownToken)),
                    }
                } else {
                    let mut text = String::new();
                    let mut run_line = line;
                    let mut content_line = line;
                    let mut seen_content = false;
                    while i < chars.len() && chars[i] != '<' {
                        let c = chars[i];
                        if !seen_content && !c.is_ascii_whitespace() {
                            content_line = run_line;
                            seen_content = true;
                        }
                        if c == '\n' {
                            run_line += 1;
                        }
                        if c == '&' {
                            text.push(decode_entity(&chars, &mut i, run_line)?);
                        } else {
                            text.push(c);
                            i += 1;
                        }
                    }
                    line = run_line;
                    out.push(Spanned {
                        line: content_line,
                        tok: Tok::Text(text),
                    });
                }
            }
            State::Tag => {
                let c = chars[i];
                if c.is_ascii_whitespace() {
                    if c == '\n' {
                        line += 1;
                    }
                    i += 1;
                } else if c == '>' {
                    out.push(Spanned {
                        line,
                        tok: Tok::Close,
                    });
                    i += 1;
                    state = State::Content;
                } else if c == '/' {
                    if chars.get(i + 1) == Some(&'>') {
                        out.push(Spanned {
                            line,
                            tok: Tok::SelfClose,
                        });
                        i += 2;
                        state = State::Content;
                    } else {
                        return Err(ParseReport::new(line, Reason::UnknownToken));
                    }
                } else if c == '=' {
                    out.push(Spanned {
                        line,
                        tok: Tok::Equals,
                    });
                    i += 1;
                } else if c == '"' {
                    let value_line = line;
                    i += 1;
                    let mut value = String::new();
                    loop {
                        match chars.get(i) {
                            None => {
                                return Err(ParseReport::new(value_line, Reason::UnknownToken));
                            }
                            Some('"') => {
                                i += 1;
                                break;
                            }
                            Some('<') => {
                                return Err(ParseReport::new(value_line, Reason::UnknownToken));
                            }
                            Some('\n') => {
                                line += 1;
                                value.push('\n');
                                i += 1;
                            }
                            Some('&') => {
                                value.push(decode_entity(&chars, &mut i, line)?);
                            }
                            Some(&ch) => {
                                value.push(ch);
                                i += 1;
                            }
                        }
                    }
                    out.push(Spanned {
                        line: value_line,
                        tok: Tok::Value(value),
                    });
                    if chars.get(i).map(|c| is_name_start(*c)).unwrap_or(false) {
                        return Err(ParseReport::new(line, Reason::UnknownToken));
                    }
                } else if is_name_start(c) {
                    let name = lex_name(&chars, &mut i, line)?;
                    out.push(Spanned {
                        line,
                        tok: Tok::Name(name),
                    });
                } else {
                    return Err(ParseReport::new(line, Reason::UnknownToken));
                }
            }
        }
    }
    Ok(out)
}

/// Lexes a name at `i`, advancing past it.
fn lex_name(chars: &[char], i: &mut usize, line: usize) -> Result<String, ParseReport> {
    if !chars.get(*i).map(|c| is_name_start(*c)).unwrap_or(false) {
        return Err(ParseReport::new(line, Reason::UnknownToken));
    }
    let mut name = String::new();
    while let Some(&c) = chars.get(*i) {
        if !is_name_char(c) {
            break;
        }
        name.push(c);
        *i += 1;
    }
    Ok(name)
}

/// Decodes one of the five predefined XML entities at `i`, advancing past
/// its `;`. Any other ampersand sequence, a bare `&` included, is an unknown-token report.
fn decode_entity(chars: &[char], i: &mut usize, line: usize) -> Result<char, ParseReport> {
    let mut j = *i + 1;
    while let Some(&c) = chars.get(j) {
        if c == ';' {
            break;
        }
        if !c.is_ascii_alphabetic() {
            return Err(ParseReport::new(line, Reason::UnknownToken));
        }
        j += 1;
    }
    let name: String = chars[*i + 1..j].iter().collect();
    let decoded = match name.as_str() {
        "amp" => '&',
        "lt" => '<',
        "gt" => '>',
        "quot" => '"',
        "apos" => '\'',
        _ => return Err(ParseReport::new(line, Reason::UnknownToken)),
    };
    if chars.get(j) != Some(&';') {
        return Err(ParseReport::new(line, Reason::UnknownToken));
    }
    *i = j + 1;
    Ok(decoded)
}

/// Skips whitespace, tracking lines; sheet whitespace is ASCII.
fn skip_ws(chars: &[char], i: &mut usize, line: &mut usize) {
    while let Some(&c) = chars.get(*i) {
        if !c.is_ascii_whitespace() {
            break;
        }
        if c == '\n' {
            *line += 1;
        }
        *i += 1;
    }
}

/// Consumes one expected character.
fn expect(chars: &[char], i: &mut usize, want: char, line: usize) -> Result<(), ParseReport> {
    if chars.get(*i) == Some(&want) {
        *i += 1;
        Ok(())
    } else {
        Err(ParseReport::new(line, Reason::UnknownToken))
    }
}

fn is_name_start(c: char) -> bool {
    c.is_ascii_alphabetic()
}

fn is_name_char(c: char) -> bool {
    c.is_ascii_alphanumeric() || c == '_' || c == '-'
}
