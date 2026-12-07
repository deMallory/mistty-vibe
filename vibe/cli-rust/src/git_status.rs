//! The git row's feed: opt in to `workspace/git/statusUpdated`, keep the latest
//! view (MTY-1256). No git call ever runs here; the app server owns probing.

use std::sync::Arc;

use serde::Deserialize;
use serde_json::{json, Value};

use crate::app::App;
use crate::server::{method, Client, GitStatusUpdatedParams};

/// Ask the server to push git status; an older server's `method_not_found`
/// leaves the row hidden.
pub fn watch(app: &App, client: &Arc<Client>) {
    let Some(session_id) = app.session.session_id.clone() else {
        return;
    };
    let client = Arc::clone(client);
    crate::work::spawn(async move {
        let params = json!({ "sessionId": session_id });
        if let Err(error) = client
            .request(method::WORKSPACE_GIT_STATUS_WATCH, params)
            .await
        {
            tracing::debug!(%error, "git status watch failed");
        }
    });
}

/// Adopt a pushed view; a malformed payload keeps the previous one. A null
/// `git` (no cwd, or not a repository) clears it and hides the row.
pub fn apply(app: &mut App, params: &Value) {
    if let Ok(update) = GitStatusUpdatedParams::deserialize(params) {
        app.git_status = update.git;
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn apply_adopts_keeps_and_clears_the_view() {
        let mut app = App::default();
        apply(
            &mut app,
            &json!({"sessionId": "s", "git": {"branch": "main", "insertions": 2}}),
        );
        let git = app.git_status.as_ref().unwrap();
        assert_eq!(git.branch.as_deref(), Some("main"));
        assert_eq!(git.insertions, 2);
        // A malformed payload keeps the previous view.
        apply(&mut app, &json!({"sessionId": "s", "git": 42}));
        assert!(app.git_status.is_some());
        // A null git view (not a repository) hides the row.
        apply(&mut app, &json!({"sessionId": "s", "git": null}));
        assert!(app.git_status.is_none());
    }
}
