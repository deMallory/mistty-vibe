//! The incremental check behind the reasoning guard.

use std::collections::{HashMap, VecDeque};

use super::ReasoningTrip;
use crate::core::config::ReasoningGuardSettings;

/// The most characters of the repeated line the notice and the note quote.
const EXCERPT_CHARS: usize = 120;
/// A line with fewer words is too generic to call a loop.
const MIN_WORDS: u32 = 4;
/// Indentation at which a line reads as code rather than prose.
const CODE_INDENT: u32 = 4;
const FNV_OFFSET: u64 = 0xcbf2_9ce4_8422_2325;
const FNV_PRIME: u64 = 0x0000_0100_0000_01b3;

/// Watches the streamed reasoning of one model call.
///
/// A fragment costs time linear in its length and memory stays bounded: the
/// window holds one entry per counted line it still covers, which is at most
/// `window_chars / min_line_chars` of them, and the line in progress keeps a
/// hash, a few counters and a short excerpt.
#[derive(Clone, Debug, PartialEq)]
pub(crate) struct ReasoningGuard {
    settings: ReasoningGuardSettings,
    action_id: String,
    /// Reasoning characters streamed so far.
    chars: u64,
    /// When the first reasoning fragment arrived, on the Runtime's clock.
    started_at: Option<u64>,
    /// The counted lines still inside the window, oldest first: each line's
    /// hash and the offset it ended at.
    window: VecDeque<(u64, u64)>,
    /// How often each hash appears in `window`.
    counts: HashMap<u64, u32>,
    line: LineScan,
    /// Inside a fenced code block, where no line counts.
    in_fence: bool,
    tripped: Option<ReasoningTrip>,
}

impl ReasoningGuard {
    pub(crate) fn new(settings: ReasoningGuardSettings, action_id: String) -> Self {
        Self {
            settings,
            action_id,
            chars: 0,
            started_at: None,
            window: VecDeque::new(),
            counts: HashMap::new(),
            line: LineScan::default(),
            in_fence: false,
            tripped: None,
        }
    }

    pub(crate) fn action_id(&self) -> &str {
        &self.action_id
    }

    /// Reads one fragment and returns the trip when the call must stop.
    ///
    /// `restart` starts the call's reasoning over, as the Runtime's own resend
    /// of the same call does. A tripped guard keeps answering with its trip.
    pub(crate) fn observe(
        &mut self,
        reasoning: &str,
        restart: bool,
        observed_at: u64,
    ) -> Option<ReasoningTrip> {
        if restart {
            *self = Self::new(self.settings, std::mem::take(&mut self.action_id));
        }
        if self.tripped.is_none() && !reasoning.is_empty() {
            let started_at = *self.started_at.get_or_insert(observed_at);
            self.scan(reasoning);
            if self.tripped.is_none() && self.chars > self.settings.max_reasoning_chars {
                self.tripped = Some(ReasoningTrip::Length { chars: self.chars });
            }
            let elapsed_ms = observed_at.saturating_sub(started_at);
            if self.tripped.is_none() && elapsed_ms > self.settings.max_reasoning_ms {
                self.tripped = Some(ReasoningTrip::Duration { elapsed_ms });
            }
        }
        self.tripped.clone()
    }

    fn scan(&mut self, reasoning: &str) {
        for character in reasoning.chars() {
            self.chars += 1;
            if character == '\n' {
                self.end_line();
                if self.tripped.is_some() {
                    return;
                }
            } else {
                self.line.push(character);
            }
        }
        self.evict();
    }

    fn end_line(&mut self) {
        let mut line = std::mem::take(&mut self.line);
        line.end_word();
        if line.is_fence() {
            self.in_fence = !self.in_fence;
            return;
        }
        if self.in_fence || !line.counts(self.settings.min_line_chars) {
            return;
        }
        self.evict();
        let hash = line.hash;
        let seen = self.counts.entry(hash).or_insert(0);
        *seen = seen.saturating_add(1);
        let count = *seen;
        self.window.push_back((hash, self.chars));
        if count >= self.settings.repeat_limit {
            self.tripped = Some(ReasoningTrip::Repetition {
                line: line.excerpt(),
                count,
            });
        }
    }

    /// Forgets the counted lines that ended before the window.
    fn evict(&mut self) {
        while let Some(&(hash, end)) = self.window.front() {
            if end.saturating_add(self.settings.window_chars) >= self.chars {
                break;
            }
            self.window.pop_front();
            if let Some(seen) = self.counts.get_mut(&hash) {
                *seen = seen.saturating_sub(1);
                if *seen == 0 {
                    self.counts.remove(&hash);
                }
            }
        }
    }
}

/// What the guard keeps of the line in progress.
///
/// The line's content starts at its first letter or digit, so bullets, quote
/// marks and emphasis never tell two lines apart while a list number still
/// does. The content is hashed lowercase with each run of whitespace read as
/// one space.
#[derive(Clone, Debug, PartialEq)]
struct LineScan {
    /// Columns of indentation before the first visible character.
    indent: u32,
    /// The first visible character, which marks a table row or a fence.
    first: Option<char>,
    /// How many visible characters the line has.
    visible: u32,
    /// How many of the leading visible characters repeat `first`.
    leading_run: u32,
    /// The last visible character, which marks a code line.
    last: Option<char>,
    /// Whether the content has started.
    content: bool,
    /// Whitespace waits here until more content follows it.
    space: bool,
    /// FNV-1a over the normalized content.
    hash: u64,
    /// Characters of normalized content.
    length: u32,
    words: u32,
    code_words: u32,
    in_word: bool,
    word_chars: u32,
    word_is_code: bool,
    excerpt: String,
    excerpt_chars: usize,
    truncated: bool,
}

impl Default for LineScan {
    fn default() -> Self {
        Self {
            indent: 0,
            first: None,
            visible: 0,
            leading_run: 0,
            last: None,
            content: false,
            space: false,
            hash: FNV_OFFSET,
            length: 0,
            words: 0,
            code_words: 0,
            in_word: false,
            word_chars: 0,
            word_is_code: false,
            excerpt: String::new(),
            excerpt_chars: 0,
            truncated: false,
        }
    }
}

impl LineScan {
    fn push(&mut self, character: char) {
        if character.is_whitespace() {
            if self.first.is_none() {
                self.indent += if character == '\t' { CODE_INDENT } else { 1 };
            }
            self.end_word();
            self.space = self.content;
            return;
        }
        let previous = self.last;
        if self.first.is_none() {
            self.first = Some(character);
        }
        if self.leading_run == self.visible && self.first == Some(character) {
            self.leading_run += 1;
        }
        self.visible += 1;
        self.last = Some(character);
        if !self.content {
            if !character.is_alphanumeric() {
                return;
            }
            self.content = true;
        }
        if self.space {
            self.space = false;
            self.hash_char(' ');
            self.excerpt_push(' ');
        }
        for lower in character.to_lowercase() {
            self.hash_char(lower);
        }
        self.excerpt_push(character);
        self.word_push(character, previous);
    }

    fn hash_char(&mut self, character: char) {
        let mut buffer = [0; 4];
        for byte in character.encode_utf8(&mut buffer).bytes() {
            self.hash = (self.hash ^ u64::from(byte)).wrapping_mul(FNV_PRIME);
        }
        self.length = self.length.saturating_add(1);
    }

    fn excerpt_push(&mut self, character: char) {
        if self.excerpt_chars < EXCERPT_CHARS {
            self.excerpt.push(character);
            self.excerpt_chars += 1;
        } else {
            self.truncated = true;
        }
    }

    /// Counts a word as code when it carries code punctuation, a call's
    /// opening parenthesis, or a path separator like `::`.
    fn word_push(&mut self, character: char, previous: Option<char>) {
        if !self.in_word {
            self.in_word = true;
            self.words += 1;
            self.word_chars = 0;
            self.word_is_code = false;
        }
        self.word_is_code |= match character {
            '_' | '=' | '<' | '>' | '{' | '}' | '[' | ']' | '$' | '`' | '|' | '@' | '/' | '\\'
            | ';' => true,
            '(' => self.word_chars > 0,
            ':' => self.word_chars > 0 && previous == Some(':'),
            _ => false,
        };
        self.word_chars += 1;
    }

    fn end_word(&mut self) {
        if self.in_word {
            self.in_word = false;
            if self.word_is_code {
                self.code_words += 1;
            }
        }
    }

    fn is_fence(&self) -> bool {
        matches!(self.first, Some('`' | '~')) && self.leading_run >= 3
    }

    /// Whether the line is prose long enough to call a repeat a loop: not
    /// indented code, not a table row, not mostly code words, and not a line
    /// that opens or closes a block or ends a statement.
    fn counts(&self, min_line_chars: u32) -> bool {
        self.length >= min_line_chars
            && self.indent < CODE_INDENT
            && self.first != Some('|')
            && self.words >= MIN_WORDS
            && self.code_words.saturating_mul(3) <= self.words
            && !matches!(self.last, Some('{' | '}' | ';'))
    }

    fn excerpt(self) -> String {
        if self.truncated {
            format!("{}...", self.excerpt)
        } else {
            self.excerpt
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const START: u64 = 1_700_000_000_000;
    const LOOP_LINE: &str = "I now genuinely recall that the answer was settled earlier, no!!";

    fn settings() -> ReasoningGuardSettings {
        ReasoningGuardSettings {
            min_line_chars: 40,
            repeat_limit: 6,
            window_chars: 60_000,
            max_reasoning_chars: 300_000,
            max_reasoning_ms: 900_000,
        }
    }

    fn guard(settings: ReasoningGuardSettings) -> ReasoningGuard {
        ReasoningGuard::new(settings, "llm-action-1".to_string())
    }

    /// Streams `text` in fragments of `size` characters, so lines straddle
    /// fragment boundaries, and returns the first trip.
    fn stream(guard: &mut ReasoningGuard, text: &str, size: usize) -> Option<ReasoningTrip> {
        let characters: Vec<char> = text.chars().collect();
        characters.chunks(size).find_map(|chunk| {
            let fragment: String = chunk.iter().collect();
            guard.observe(&fragment, false, START)
        })
    }

    fn repeated(line: &str, times: usize) -> String {
        format!("{line}\n").repeat(times)
    }

    ///
    /// *Prepare*: A guard with the default thresholds.
    /// *Do*: Stream one prose line five times, then a sixth time, in small
    /// fragments.
    /// *Assert*: Five pass and the sixth trips with the line and its count.
    ///
    #[test]
    fn the_sixth_sighting_of_a_line_trips() {
        // Prepare
        let mut guard = guard(settings());

        // Do
        let five = stream(&mut guard, &repeated(LOOP_LINE, 5), 7);
        let sixth = stream(&mut guard, &repeated(LOOP_LINE, 1), 7);

        // Assert
        assert_eq!(five, None);
        assert_eq!(
            sixth,
            Some(ReasoningTrip::Repetition {
                line: LOOP_LINE.to_string(),
                count: 6,
            })
        );
    }

    ///
    /// *Prepare*: A guard with the default thresholds.
    /// *Do*: Stream the same line six times behind different bullets, case,
    /// spacing and a shallow indent.
    /// *Assert*: The sightings count as one line and trip.
    ///
    #[test]
    fn markers_case_and_spacing_do_not_tell_lines_apart() {
        // Prepare
        let mut guard = guard(settings());
        let variants = [
            "- I now genuinely recall that the answer was settled earlier",
            "* I now genuinely recall that the answer was settled earlier",
            "> I NOW genuinely   recall that the answer was settled earlier",
            "  I now genuinely recall that the answer was settled earlier",
            "**I now genuinely recall that the answer was settled earlier",
            "I now genuinely recall that\tthe answer was settled earlier",
        ];

        // Do
        let trip = stream(&mut guard, &format!("{}\n", variants.join("\n")), 11);

        // Assert
        assert!(
            matches!(trip, Some(ReasoningTrip::Repetition { count: 6, .. })),
            "{trip:?}"
        );
    }

    ///
    /// *Prepare*: A guard with the default thresholds.
    /// *Do*: Stream each kind of line a long reasoning repeats on purpose,
    /// twenty times over.
    /// *Assert*: None of them trips.
    ///
    #[test]
    fn list_skeletons_code_tables_and_short_lines_never_trip() {
        // Prepare
        let mut guard = guard(settings());
        let numbered: String = (1..=20)
            .map(|step| format!("{step}. Check that the parser handles this input correctly\n"))
            .collect();
        let fenced = format!(
            "```\n{}```\n",
            repeated(
                "This prose line sits inside a fenced block of sample output",
                20
            )
        );
        let text = [
            numbered,
            fenced,
            repeated(
                "    This prose line is indented like a code block in markdown",
                20,
            ),
            repeated(
                "\tThis prose line is indented with a tab like a code block",
                20,
            ),
            repeated(
                "| column one | column two | column three | column four |",
                20,
            ),
            repeated(
                "let value = compute_the_answer(input, options, more_options);",
                20,
            ),
            repeated("if value_is_ready(state) && retries_left(state) > 0 {", 20),
            repeated(
                "self.state.turn.phase = next_phase(self.state.turn.phase)",
                20,
            ),
            repeated("Let me check that again.", 20),
            repeated("Wait, no, that is wrong", 20),
        ]
        .concat();

        // Do
        let trip = stream(&mut guard, &text, 13);

        // Assert
        assert_eq!(trip, None);
    }

    ///
    /// *Prepare*: A guard with the default thresholds.
    /// *Do*: Stream 290,000 characters of reasoning whose lines never repeat,
    /// then push it past the character ceiling.
    /// *Assert*: Nothing trips before the ceiling, and the ceiling trips.
    ///
    #[test]
    fn long_reasoning_without_repetition_runs_to_the_ceiling() {
        // Prepare
        let mut guard = guard(settings());
        let mut text = String::new();
        let mut step = 0_u64;
        while text.len() < 290_000 {
            step += 1;
            text.push_str(&format!(
                "Step {step} looks at another part of the problem before moving on.\n"
            ));
        }

        // Do
        let before = stream(&mut guard, &text, 4_096);
        let past = guard.observe(&"x".repeat(20_000), false, START);

        // Assert
        assert_eq!(before, None);
        assert!(
            matches!(past, Some(ReasoningTrip::Length { chars }) if chars > 300_000),
            "{past:?}"
        );
    }

    ///
    /// *Prepare*: A guard whose window holds 2,000 characters.
    /// *Do*: Stream a line five times, then more than a window of other
    /// lines, then the line five more times.
    /// *Assert*: The early sightings left the window, so nothing trips.
    ///
    #[test]
    fn the_window_forgets_old_sightings() {
        // Prepare
        let mut guard = guard(ReasoningGuardSettings {
            window_chars: 2_000,
            ..settings()
        });
        let filler: String = (1..=60)
            .map(|step| format!("Filler line {step} moves the reasoning somewhere new.\n"))
            .collect();

        // Do
        let trip = stream(
            &mut guard,
            &[repeated(LOOP_LINE, 5), filler, repeated(LOOP_LINE, 5)].concat(),
            64,
        );

        // Assert
        assert_eq!(trip, None);
        assert!(guard.window.len() <= 2_000 / 40 + 1);
    }

    ///
    /// *Prepare*: A guard that saw a line five times.
    /// *Do*: Restart the call's reasoning and stream the line once more.
    /// *Assert*: The restart forgot the earlier sightings.
    ///
    #[test]
    fn a_restart_starts_the_count_over() {
        // Prepare
        let mut guard = guard(settings());
        assert_eq!(stream(&mut guard, &repeated(LOOP_LINE, 5), 32), None);

        // Do
        let trip = guard.observe(&repeated(LOOP_LINE, 1), true, START);

        // Assert
        assert_eq!(trip, None);
        assert_eq!(guard.action_id(), "llm-action-1");
    }

    ///
    /// *Prepare*: A guard with the default fifteen-minute ceiling.
    /// *Do*: Stream a first fragment, then one just past the ceiling.
    /// *Assert*: The late fragment trips with the elapsed time.
    ///
    #[test]
    fn reasoning_past_the_time_ceiling_trips() {
        // Prepare
        let mut guard = guard(settings());
        assert_eq!(guard.observe("Thinking about it.", false, START), None);

        // Do
        let trip = guard.observe(" Still thinking.", false, START + 900_001);

        // Assert
        assert_eq!(
            trip,
            Some(ReasoningTrip::Duration {
                elapsed_ms: 900_001
            })
        );
    }

    ///
    /// *Prepare*: A guard that tripped on a repeated line.
    /// *Do*: Stream another, unrelated fragment.
    /// *Assert*: It keeps answering with the same trip.
    ///
    #[test]
    fn a_tripped_guard_stays_tripped() {
        // Prepare
        let mut guard = guard(settings());
        let trip = stream(&mut guard, &repeated(LOOP_LINE, 6), 64);
        assert!(trip.is_some());

        // Do
        let again = guard.observe("Something else entirely.\n", false, START);

        // Assert
        assert_eq!(again, trip);
    }

    ///
    /// *Prepare*: A guard and a repeated line longer than the excerpt.
    /// *Do*: Stream it six times.
    /// *Assert*: The trip quotes the first 120 characters and marks the cut.
    ///
    #[test]
    fn a_long_line_is_quoted_cut_short() {
        // Prepare
        let mut guard = guard(settings());
        let long = "word ".repeat(40);
        let long = long.trim_end();

        // Do
        let trip = stream(&mut guard, &repeated(long, 6), 100);

        // Assert
        let Some(ReasoningTrip::Repetition { line, .. }) = trip else {
            panic!("the long line trips: {trip:?}");
        };
        assert_eq!(line, format!("{}...", &long[..120]));
    }
}
