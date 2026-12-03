//! Approval options: the prompt rows come from what the server offered.

use vibe_rs::approval::{ApprovalOption, DIRECTORY_RECURSIVE_SCOPE, options_for};
use vibe_rs::server::{ApprovalDecisionType, ApprovalDetail};

#[test]
fn base_prompt_keeps_the_four_rows() {
    let detail = ApprovalDetail::default();
    assert_eq!(
        options_for(&detail),
        vec![
            ApprovalOption::Once,
            ApprovalOption::Session,
            ApprovalOption::Permanent,
            ApprovalOption::Deny,
        ]
    );
}

#[test]
fn offered_folder_scope_and_ttl_add_rows_before_deny() {
    let detail = ApprovalDetail {
        path_scope_choices: vec!["exact".to_owned(), DIRECTORY_RECURSIVE_SCOPE.to_owned()],
        grant_ttl_hours: Some(8.0),
        ..Default::default()
    };

    let options = options_for(&detail);

    assert_eq!(
        options,
        vec![
            ApprovalOption::Once,
            ApprovalOption::Session,
            ApprovalOption::Permanent,
            ApprovalOption::FolderSession,
            ApprovalOption::TimedSession,
            ApprovalOption::Deny,
        ]
    );
    assert_eq!(
        ApprovalOption::FolderSession.label(None),
        "Allow this folder for this session"
    );
    assert_eq!(ApprovalOption::TimedSession.label(Some(8.0)), "Allow for 8 hours");
}

#[test]
fn folder_and_timed_rows_send_the_scope_the_server_offered() {
    let detail = ApprovalDetail {
        path_scope_choices: vec![DIRECTORY_RECURSIVE_SCOPE.to_owned()],
        grant_ttl_hours: Some(8.0),
        ..Default::default()
    };
    let options = options_for(&detail);

    assert_eq!(
        options[3].decision(None),
        (
            ApprovalDecisionType::ApproveForSession,
            Some(DIRECTORY_RECURSIVE_SCOPE),
            None
        )
    );
    assert_eq!(
        options[4].decision(Some(8.0)),
        (ApprovalDecisionType::ApproveForSession, None, Some(8.0))
    );
    assert_eq!(
        ApprovalOption::Deny.decision(None),
        (ApprovalDecisionType::Deny, None, None)
    );
}
