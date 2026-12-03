//! Parse failure report: file, line, and a closed-vocabulary reason.

use std::fmt;

/// Why a sheet was rejected; the closed vocabulary from the design doc's 7.4.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Reason {
    UnknownElement,
    UnknownAttribute,
    UnknownToken,
    RawColor,
    UnknownComponent,
    BadProp,
    BadValue,
    MisplacedText,
    SizeLimit,
}

impl Reason {
    /// The stable hyphenated name, for story descriptions and logs.
    pub fn as_str(self) -> &'static str {
        match self {
            Reason::UnknownElement => "unknown-element",
            Reason::UnknownAttribute => "unknown-attribute",
            Reason::UnknownToken => "unknown-token",
            Reason::RawColor => "raw-color",
            Reason::UnknownComponent => "unknown-component",
            Reason::BadProp => "bad-prop",
            Reason::BadValue => "bad-value",
            Reason::MisplacedText => "misplaced-text",
            Reason::SizeLimit => "size-limit",
        }
    }
}

impl fmt::Display for Reason {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(self.as_str())
    }
}

/// One parse failure. `file` defaults to `<sheet>`; the caller sets the real path.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ParseReport {
    pub file: String,
    pub line: usize,
    pub reason: Reason,
}

impl ParseReport {
    pub fn new(line: usize, reason: Reason) -> Self {
        Self {
            file: "<sheet>".to_string(),
            line,
            reason,
        }
    }

    /// Sets the file the report belongs to.
    pub fn at_file(mut self, file: &str) -> Self {
        self.file = file.to_string();
        self
    }
}

impl fmt::Display for ParseReport {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{}:{}: {}", self.file, self.line, self.reason)
    }
}
