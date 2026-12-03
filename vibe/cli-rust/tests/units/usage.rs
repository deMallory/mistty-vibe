//! `/usage` block text: the empty one-liner, and the padded code-fence rows.

use vibe_rs::app::App;
use vibe_rs::commands::usage::usage_text;

#[test]
fn no_model_calls_yet() {
    let app = App::default();
    assert_eq!(usage_text(&app), "No model calls yet.");
}

#[test]
fn block_rows_with_cached_input_and_cost() {
    let mut app = App::default();
    app.session.stats.model_calls = Some(3);
    app.session.stats.session_prompt_tokens = 1_234_567;
    app.session.stats.session_completion_tokens = 89_012;
    app.session.stats.session_cached_tokens = 1_000_000;
    app.session.stats.input_price_per_million = 3.0;
    app.session.stats.output_price_per_million = 15.0;
    app.session.stats.cached_input_price_per_million = Some(0.3);

    let text = usage_text(&app);
    let expected = [
        "```",
        "Session usage:",
        "  Input tokens:   1,234,567 (1,000,000 cached)",
        "  Output tokens:  89,012",
        "  Total tokens:   1,323,579",
        "  Model calls:    3",
        "  Cost:           $2.3389",
        "```",
    ]
    .join("\n");
    assert_eq!(text, expected);
}

#[test]
fn cached_suffix_dropped_when_nothing_cached() {
    let mut app = App::default();
    app.session.stats.model_calls = Some(1);
    app.session.stats.session_prompt_tokens = 500;
    let text = usage_text(&app);
    assert!(text.contains("  Input tokens:   500\n"));
    assert!(!text.contains("cached"));
}
