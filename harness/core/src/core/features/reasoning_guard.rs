//! Stops a model call whose streamed reasoning loops on itself.
//!
//! A model can reason in circles for many minutes, and a queued steer only
//! lands once the call ends. The Runtime feeds each streamed reasoning fragment
//! to the `ReasoningGuard`, which trips on a line that keeps coming back or
//! on a per-call ceiling. The Runtime then cancels the call and reports the
//! trip as its failure, and the turn decides: the first stop resends the call
//! with a note, a second one ends the turn.

use serde::{Deserialize, Serialize};
use serde_json::json;

use crate::core::wire::content::text_content;
use crate::core::wire::message::{Message, StoredMessage};
use crate::core::wire::tool::ProtocolError;

// Only the Python binding streams reasoning to the Core, so other hosts never
// build the detector.
mod detector;

pub(crate) use detector::ReasoningGuard;

/// The failure code of a call the guard stopped.
pub(crate) const REASONING_LOOP_CODE: &str = "reasoning_loop";
const ACT_NOW: &str = "Do not start that reasoning over. Act now: call a tool, ask the user a question, or give your answer.";

/// Why the guard stopped a model call.
///
/// It rides the failure's details, so the Core reads the trip back without
/// parsing the message.
#[derive(Clone, Debug, Deserialize, Serialize, PartialEq, Eq)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub(crate) enum ReasoningTrip {
    /// One line came back `count` times within the window. `line` is its
    /// excerpt, cut to the detector's quote length.
    Repetition { line: String, count: u32 },
    /// The reasoning passed the character ceiling.
    Length { chars: u64 },
    /// The reasoning ran past the time ceiling.
    Duration { elapsed_ms: u64 },
}

impl ReasoningTrip {
    /// The trip a failed call reports, or `None` when the guard did not stop it.
    pub(crate) fn of(error: &ProtocolError) -> Option<Self> {
        if error.code != REASONING_LOOP_CODE {
            return None;
        }
        serde_json::from_value(error.details.get("reasoningLoop")?.clone()).ok()
    }

    /// The failure the stopped call reports.
    ///
    /// It is never retryable, so a provider retry never resends it. `retry`
    /// says whether the turn sends the call again, and only the wording
    /// follows it.
    pub(crate) fn error(&self, retry: bool) -> ProtocolError {
        let why = match self {
            Self::Repetition { line, count } => {
                format!("its reasoning repeated \"{line}\" {count} times")
            }
            Self::Length { chars } => format!("its reasoning passed {chars} characters"),
            Self::Duration { elapsed_ms } => {
                format!("it reasoned for {} seconds", elapsed_ms / 1_000)
            }
        };
        let next = if retry {
            "Retrying once with a note to act."
        } else {
            "It already retried once this turn, so the turn stopped."
        };
        ProtocolError {
            code: REASONING_LOOP_CODE.to_string(),
            message: format!("Stopped the model call because {why}. {next}"),
            retryable: false,
            details: json!({ "reasoningLoop": self }),
        }
    }

    /// The model-only message the resent call reads after its history.
    pub(crate) fn note(&self) -> StoredMessage {
        let why = match self {
            Self::Repetition { line, .. } => format!(
                "Your previous reasoning was stopped because it kept repeating this line: \"{line}\"."
            ),
            Self::Length { chars } => format!(
                "Your previous reasoning was stopped after {chars} characters without a tool call or an answer."
            ),
            Self::Duration { elapsed_ms } => format!(
                "Your previous reasoning was stopped after {} seconds without a tool call or an answer.",
                elapsed_ms / 1_000
            ),
        };
        StoredMessage::injected(Message::user(text_content(format!("{why} {ACT_NOW}"))))
    }
}

#[cfg(test)]
mod tests {
    use rstest::rstest;

    use super::*;

    fn repetition() -> ReasoningTrip {
        ReasoningTrip::Repetition {
            line: "I now genuinely recall the answer".to_string(),
            count: 6,
        }
    }

    fn note_text(note: &StoredMessage) -> String {
        let Message::User { content, .. } = &note.message else {
            panic!("the note is a user message");
        };
        serde_json::to_string(content).expect("the note content serializes")
    }

    ///
    /// *Prepare*: A trip of each kind.
    /// *Do*: Build the failure it reports, then read the trip back from it.
    /// *Assert*: The failure is not retryable and gives back the same trip.
    ///
    #[rstest]
    #[case::a_repetition(repetition())]
    #[case::a_length(ReasoningTrip::Length { chars: 300_001 })]
    #[case::a_duration(ReasoningTrip::Duration { elapsed_ms: 900_500 })]
    fn a_trip_reads_back_from_its_failure(#[case] trip: ReasoningTrip) {
        // Do
        let error = trip.error(true);

        // Assert
        assert_eq!(error.code, "reasoning_loop");
        assert!(!error.retryable);
        assert_eq!(ReasoningTrip::of(&error), Some(trip));
    }

    ///
    /// *Prepare*: A provider failure, and a guard failure whose details lost
    /// the trip.
    /// *Do*: Read a trip from each.
    /// *Assert*: Neither reads as a trip.
    ///
    #[test]
    fn other_failures_are_not_trips() {
        // Prepare
        let provider = ProtocolError {
            code: "model_stream_failed".to_string(),
            message: "503".to_string(),
            retryable: true,
            details: json!({"reasoningLoop": {"kind": "length", "chars": 1}}),
        };
        let mut stripped = repetition().error(true);
        stripped.details = json!({});

        // Do / Assert
        assert_eq!(ReasoningTrip::of(&provider), None);
        assert_eq!(ReasoningTrip::of(&stripped), None);
    }

    ///
    /// *Prepare*: A repetition trip.
    /// *Do*: Build its failure for a turn that retries and for one that stops.
    /// *Assert*: The message names the line and says what happens next.
    ///
    #[test]
    fn the_message_says_what_repeated_and_what_happens_next() {
        // Do
        let retried = repetition().error(true);
        let stopped = repetition().error(false);

        // Assert
        assert_eq!(
            retried.message,
            "Stopped the model call because its reasoning repeated \"I now genuinely recall the answer\" 6 times. Retrying once with a note to act."
        );
        assert_eq!(
            stopped.message,
            "Stopped the model call because its reasoning repeated \"I now genuinely recall the answer\" 6 times. It already retried once this turn, so the turn stopped."
        );
    }

    ///
    /// *Prepare*: A repetition trip.
    /// *Do*: Build its note.
    /// *Assert*: The note is model-only, names the line and tells the model to act.
    ///
    #[test]
    fn the_note_names_the_line_and_asks_for_an_action() {
        // Do
        let note = repetition().note();

        // Assert
        assert_eq!(note, StoredMessage::injected(note.message.clone()));
        let text = note_text(&note);
        assert!(text.contains("I now genuinely recall the answer"), "{text}");
        assert!(
            text.contains("call a tool, ask the user a question, or give your answer"),
            "{text}"
        );
    }
}
