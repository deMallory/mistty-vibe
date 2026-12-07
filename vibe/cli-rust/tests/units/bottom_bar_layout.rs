//! The bottom bar's rows: model, session with the cwd and its copy icon once
//! shortened, and the context gauge; each row narrows on its own.

use serde_json::json;

use vibe_rs::app::App;
use vibe_rs::server::PublicSessionArtifact;
use vibe_rs::ui::footer_fit::elide_path;

use crate::support::{bottom_bar_last_row, bottom_bar_rows};

const URL: &str = "https://github.com/mistral-ai/vibe/pull/123";

fn pr(id: &str, number: u64, status: Option<&str>) -> PublicSessionArtifact {
    serde_json::from_value(json!({
        "id": id,
        "sessionId": "s",
        "kind": "pull_request",
        "provider": "github",
        "externalKey": format!("github.com/mistral-ai/vibe/pull/{number}"),
        "externalUrl": URL,
        "discoveredAt": "2026-10-18T10:00:00+00:00",
        "details": { "pullRequestNumber": number, "state": "open", "prStatus": status },
    }))
    .expect("artifact")
}

fn app() -> App {
    let mut app = App::default();
    app.session.cwd = Some("/tmp/project".into());
    app.session.artifacts = vec![pr("a1", 123, Some("mergeable"))];
    app.session.startup_config.active_model = "mistral-medium-3.5[high]".into();
    app.session.tokens = (23_000, 600_000);
    app.artifacts_modal.enabled = true;
    app
}

#[test]
fn a_wide_bar_shows_the_model_session_and_context_rows() {
    let rows = bottom_bar_rows(&mut app(), 120);

    assert_eq!(rows.len(), 3, "{rows:?}");
    assert_eq!(rows[0].trim_end(), "mistral-medium-3.5[high]", "{rows:?}");
    assert!(
        rows[1].starts_with("MISTTy · ← sessions · /tmp/project "),
        "{rows:?}"
    );
    assert!(
        !rows.iter().any(|row| row.contains("#123")),
        "PRs live on the rail: {rows:?}"
    );
    assert!(
        rows[2].trim_end().ends_with("ctx ▎      23k/600k"),
        "{rows:?}"
    );
}

#[test]
fn the_rows_narrow_on_their_own() {
    let mut app = app();
    app.chat_input.input = "draft".into();
    app.session.cwd = Some("~/work/dashboard/vibe/cli-rust".into());
    let mut rows = |width| bottom_bar_rows(&mut app, width);

    let wide = rows(50);
    assert_eq!(
        wide[1].trim_end(),
        "MISTTy · ~/work/dashboard/vibe/cli-rust"
    );
    assert_eq!(wide[2].trim_end(), "ctx ▎      23k/600k");
    let narrow = rows(38);
    assert_eq!(
        narrow[1].trim_end(),
        "MISTTy · …/dashboard/vibe/cli-rust ⧉",
        "the cwd shortens and gains its copy icon: {:?}",
        narrow[1]
    );
    assert_eq!(narrow[2].trim_end(), "ctx ▎      23k/600k");
    let tight = rows(20);
    assert_eq!(tight[1].trim_end(), "MISTTy · …rust ⧉");
    assert_eq!(tight[2].trim_end(), "ctx ▎      23k/600k");
    assert_eq!(
        rows(10)[2].trim_end(),
        "ctx ▁ 4%",
        "the gauge turns into a level"
    );
    assert_eq!(rows(7)[2].trim_end(), "ctx ▁");
}

#[test]
fn no_git_row_renders_without_a_push() {
    let rows = bottom_bar_rows(&mut app(), 120);

    assert!(!rows.iter().any(|row| row.contains('⎇')), "{rows:?}");
}

#[test]
fn the_gauge_reads_the_token_counts_and_its_short_form_never_more_than_full() {
    let mut app = app();
    app.session.tokens = (700_000, 600_000);

    assert!(bottom_bar_last_row(&mut app, 120)
        .trim_end()
        .ends_with("ctx ██████ 700k/600k"));
    assert_eq!(bottom_bar_last_row(&mut app, 7).trim_end(), "ctx █");
}

#[test]
fn a_long_path_keeps_its_last_components() {
    assert_eq!(
        elide_path("~/work/dashboard/vibe", 21),
        "~/work/dashboard/vibe"
    );
    assert_eq!(elide_path("~/work/dashboard/vibe", 16), "…/dashboard/vibe");
    assert_eq!(elide_path("~/work/dashboard/vibe", 8), "…/vibe");
    assert_eq!(elide_path("~/work/dashboard/vibe", 4), "…ibe");
    assert_eq!(elide_path("~/work/dashboard/vibe", 0), "");
}

#[test]
fn a_long_component_shrinks_word_by_word() {
    let path = "~/code/fix-uv-is-too-old/vibe";
    assert_eq!(elide_path(path, 24), "…/fix-uv-is-too-old/vibe");
    assert_eq!(elide_path(path, 20), "…uv-is-too-old/vibe");
    assert_eq!(elide_path(path, 12), "…old/vibe");
    assert_eq!(elide_path(path, 8), "…/vibe");
}

#[test]
fn a_pending_quit_hint_takes_the_last_row() {
    let mut app = app();
    assert_eq!(
        vibe_rs::input::handle_priority_key(
            &mut app,
            &crate::support::stub(),
            crate::support::ctrl('c')
        ),
        Some(false)
    );

    let rows = bottom_bar_rows(&mut app, 120);

    assert!(
        rows.last()
            .unwrap()
            .starts_with("Press Ctrl+C again to quit "),
        "{rows:?}"
    );
    assert!(!rows.iter().any(|row| row.contains(['⧉', '⎇'])), "{rows:?}");
    assert!(app.view.bottom_bar_links.is_empty());
}

#[test]
fn without_a_context_window_the_session_row_stands_alone() {
    let mut app = app();
    app.session.tokens = (5, 0);

    let rows = bottom_bar_rows(&mut app, 120);

    assert_eq!(rows.len(), 2, "{rows:?}");
    assert_eq!(rows[1].trim_end(), "MISTTy · ← sessions · /tmp/project");
}

#[test]
fn windows_paths_keep_their_last_components_too() {
    assert_eq!(
        elide_path(r"C:\Users\me\work\dashboard", 12),
        r"…\dashboard"
    );
    assert_eq!(
        elide_path(r"C:\Users\me\work\dashboard", 17),
        r"…\work\dashboard"
    );
}

#[test]
fn wide_paths_are_cut_on_whole_cells() {
    assert_eq!(elide_path("~/工作/项目/仓库", 8), "…/仓库");
    assert_eq!(elide_path("~/工作/项目/仓库", 4), "…库");
    assert_eq!(elide_path("~/工作/项目/仓库", 2), "…");
    assert_eq!(elide_path("~/abc", 1), "…");
}
