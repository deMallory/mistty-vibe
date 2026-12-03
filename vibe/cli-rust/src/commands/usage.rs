//! `/usage`: the session usage block committed to the transcript.

use crate::app::App;
use crate::utils::text::thousands;

/// The `/usage` block text: a header plus padded rows in a code fence, or the
/// one-line form when no model call has been recorded yet.
pub fn usage_text(app: &App) -> String {
    let stats = &app.session.stats;
    if stats.model_calls.unwrap_or(0) == 0
        && stats.session_prompt_tokens == 0
        && stats.session_completion_tokens == 0
    {
        return "No model calls yet.".to_owned();
    }
    let rows = vec![
        row("Input tokens:", &input_value(stats)),
        row(
            "Output tokens:",
            &thousands(stats.session_completion_tokens),
        ),
        row("Total tokens:", &thousands(stats.total_tokens())),
        row("Model calls:", &thousands(stats.model_calls.unwrap_or(0))),
        row("Cost:", &format!("${:.4}", stats.cost())),
    ];
    let block = std::iter::once("Session usage:".to_owned())
        .chain(rows)
        .collect::<Vec<_>>()
        .join("\n");
    format!("```\n{block}\n```")
}

/// One row: the label indented two spaces, the value starting at column 18.
fn row(label: &str, value: &str) -> String {
    let pad = 16usize.saturating_sub(label.chars().count());
    format!("  {label}{}{value}", " ".repeat(pad))
}

/// `1,234,567 (1,000,000 cached)`, without the suffix when nothing cached.
fn input_value(stats: &crate::server::SessionStats) -> String {
    if stats.session_cached_tokens > 0 {
        format!(
            "{} ({} cached)",
            thousands(stats.session_prompt_tokens),
            thousands(stats.session_cached_tokens)
        )
    } else {
        thousands(stats.session_prompt_tokens)
    }
}
