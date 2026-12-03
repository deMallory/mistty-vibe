//! Run marks and the elapsed clock for the workflow dock, ported from the
//! 2.x `workflow_progress`/`workflow_clock`: the braille spinner for a
//! running row, a word-glyph for every settled status, and `3m05s` clocks.

use crate::server::WorkflowRunChildView;

/// Braille spinner, walked by elapsed time.
const SPINNER: [&str; 10] = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"];
/// One spinner glyph per this many ms of pulse.
const SPINNER_STEP_MS: usize = 66;

/// A workflow child is running only while its status is the string `running`.
pub fn child_running(child: &WorkflowRunChildView) -> bool {
    child.status == "running"
}

/// The pulse the rows draw with this frame, from wall-clock milliseconds.
pub fn pulse(now_ms: u128) -> usize {
    usize::try_from(now_ms / SPINNER_STEP_MS as u128).unwrap_or(usize::MAX)
}

/// The run row's mark: the spinner while running, then one glyph per status.
pub fn run_mark(status: &str, pulse: usize, row: usize) -> &'static str {
    match status {
        "running" => SPINNER[(pulse + row) % SPINNER.len()],
        "awaiting_user" => "?",
        "paused" => "⏸",
        "completed" => "✓",
        "failed" | "interrupted" => "✗",
        _ => "◌",
    }
}

/// `42s`, `3m05s` or `1h02m` for a millisecond count.
pub fn format_elapsed(ms: u64) -> String {
    let seconds = ms / 1000;
    if seconds < 60 {
        format!("{seconds}s")
    } else if seconds < 3600 {
        format!("{}m{:02}s", seconds / 60, seconds % 60)
    } else {
        format!("{}h{:02}m", seconds / 3600, (seconds % 3600) / 60)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_spinner_walks_with_the_pulse() {
        assert_eq!(run_mark("running", 0, 0), SPINNER[0]);
        assert_eq!(run_mark("running", 1, 0), SPINNER[1]);
        // The row staggers the mark so neighbouring rows differ.
        assert_eq!(run_mark("running", 0, 1), SPINNER[1]);
        assert_eq!(run_mark("running", 10, 0), SPINNER[0]);
    }

    #[test]
    fn settled_statuses_get_word_glyphs() {
        assert_eq!(run_mark("awaiting_user", 0, 0), "?");
        assert_eq!(run_mark("paused", 0, 0), "⏸");
        assert_eq!(run_mark("completed", 0, 0), "✓");
        assert_eq!(run_mark("failed", 0, 0), "✗");
        assert_eq!(run_mark("interrupted", 0, 0), "✗");
        assert_eq!(run_mark("budget_limited", 0, 0), "◌");
    }

    #[test]
    fn elapsed_formats_as_seconds_minutes_then_hours() {
        assert_eq!(format_elapsed(0), "0s");
        assert_eq!(format_elapsed(42_000), "42s");
        assert_eq!(format_elapsed(185_000), "3m05s");
        assert_eq!(format_elapsed(3_720_000), "1h02m");
    }

    #[test]
    fn a_child_runs_only_while_its_status_says_so() {
        let mut child = WorkflowRunChildView::default();
        assert!(!child_running(&child));
        child.status = "running".to_owned();
        assert!(child_running(&child));
        child.status = "completed".to_owned();
        assert!(!child_running(&child));
    }
}
