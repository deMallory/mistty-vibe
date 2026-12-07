//! The approval answers a prompt offers, in display order.

use crate::server::{ApprovalDecisionType, ApprovalDetail, GrantScope};

#[derive(Debug, Clone, PartialEq)]
pub struct ApprovalOption {
    pub label: String,
    pub decision: ApprovalDecisionType,
    /// A folder-wide session grant (MTY-1236).
    pub path_scope: Option<&'static str>,
    /// A timed session grant (MTY-1236).
    pub grant_ttl_hours: Option<f64>,
}

pub const DIRECTORY_RECURSIVE_SCOPE: &str = "directory_recursive";

const ANSWERS: [(&str, &str, ApprovalDecisionType); 4] = [
    ("approve", "Allow once", ApprovalDecisionType::Approve),
    (
        "approve_for_session",
        "Allow for remainder of this session",
        ApprovalDecisionType::ApproveForSession,
    ),
    (
        "approve_permanently",
        "Always allow",
        ApprovalDecisionType::ApprovePermanently,
    ),
    ("deny", "Deny", ApprovalDecisionType::Deny),
];

/// Older servers send no `choices`: they offer every answer.
pub fn options(detail: &ApprovalDetail) -> Vec<ApprovalOption> {
    let offered =
        |wire: &str| detail.choices.is_empty() || detail.choices.iter().any(|c| c == wire);
    let mut options = Vec::new();
    for &(wire, label, decision) in &ANSWERS {
        if !offered(wire) {
            continue;
        }
        if decision == ApprovalDecisionType::Deny && offered("approve_for_session") {
            options.extend(scoped_session_options(detail));
        }
        let scope = detail
            .grant_scopes
            .get(wire)
            .map(|scopes| scope_text(scopes))
            .unwrap_or_default();
        let label = if scope.is_empty() {
            label.to_owned()
        } else {
            format!("{label} ({scope})")
        };
        options.push(plain(label, decision));
    }
    options
}

fn plain(label: String, decision: ApprovalDecisionType) -> ApprovalOption {
    ApprovalOption {
        label,
        decision,
        path_scope: None,
        grant_ttl_hours: None,
    }
}

fn scoped_session_options(detail: &ApprovalDetail) -> Vec<ApprovalOption> {
    let mut options = Vec::new();
    if detail
        .path_scope_choices
        .iter()
        .any(|choice| choice == DIRECTORY_RECURSIVE_SCOPE)
    {
        options.push(ApprovalOption {
            path_scope: Some(DIRECTORY_RECURSIVE_SCOPE),
            ..plain(
                "Allow this folder for this session".to_owned(),
                ApprovalDecisionType::ApproveForSession,
            )
        });
    }
    if let Some(hours) = detail.grant_ttl_hours {
        let label = if hours.fract() == 0.0 {
            format!("Allow for {} hours", hours as u64)
        } else {
            format!("Allow for {hours} hours")
        };
        options.push(ApprovalOption {
            grant_ttl_hours: Some(hours),
            ..plain(label, ApprovalDecisionType::ApproveForSession)
        });
    }
    options
}

fn scope_text(scopes: &[GrantScope]) -> String {
    scopes
        .iter()
        .filter_map(|scope| {
            let subject = scope.subject.as_deref();
            match (scope.kind.as_str(), subject) {
                ("reads_under", Some(s)) => Some(format!("reading files under {s}")),
                ("paths_under", Some(s)) => Some(format!("files under {s}")),
                ("command_prefix", Some(s)) => Some(format!("commands starting with \"{s}\"")),
                ("exact_command", _) => Some("this exact command".to_owned()),
                ("exact_call", Some(s)) => Some(format!("this exact change to {s}")),
                ("workspace_edits", _) => Some("edits inside this workspace".to_owned()),
                ("tool", Some(s)) => Some(format!("every {s} call")),
                (_, s) => s.map(str::to_owned),
            }
        })
        .collect::<Vec<_>>()
        .join(", ")
}
