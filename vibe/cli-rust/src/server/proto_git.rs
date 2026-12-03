//! `workspace/git/statusUpdated` payloads (ADR 0014: every field defaults, so
//! an older or newer app server still parses).

use serde::Deserialize;

#[derive(Debug, Clone, Default, PartialEq, Deserialize)]
#[serde(default, rename_all = "camelCase")]
pub struct GitStatusView {
    pub branch: Option<String>,
    pub worktree: Option<String>,
    pub insertions: u64,
    pub deletions: u64,
    pub conflicts: bool,
    pub staged: bool,
    pub unstaged: bool,
    pub untracked: bool,
    pub pull_request: Option<u64>,
}

#[derive(Debug, Clone, Default, Deserialize)]
#[serde(default, rename_all = "camelCase")]
pub struct GitStatusUpdatedParams {
    pub session_id: String,
    /// Null when the session has no cwd or the cwd is not a repository.
    pub git: Option<GitStatusView>,
}
