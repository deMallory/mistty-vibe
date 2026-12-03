//! The `input/resources/read` lists behind the typed `@` prefixes.
//!
//! The app server owns the provider data and serves it in one read at session
//! start; this client scores and renders it locally. Accepting an entry inserts
//! the `@`-token as a mention, like an `@file`.

use std::collections::BTreeMap;
use std::sync::Arc;

use serde::Deserialize;
use serde_json::{json, Value};

use crate::app::App;
use crate::server::{method, Client};

/// One completable `@` resource; `name` is the token inserted on accept, after the `@`.
#[derive(Debug, Clone, Default, PartialEq, Eq, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct InputResourceItem {
    pub name: String,
    #[serde(default)]
    pub label: String,
    #[serde(default)]
    pub description: String,
}

/// One argument slot of a slash command; `values` names a value list.
#[derive(Debug, Clone, Default, PartialEq, Eq, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct InputCommandArgument {
    pub name: String,
    #[serde(default)]
    pub values: Option<String>,
    #[serde(default)]
    pub description: String,
}

/// A slash command's argument spec; `aliases` include the leading `/`.
#[derive(Debug, Clone, Default, PartialEq, Eq, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct InputCommandSpec {
    #[serde(default)]
    pub aliases: Vec<String>,
    #[serde(default)]
    pub arguments: Vec<InputCommandArgument>,
    #[serde(default)]
    pub description: String,
}

/// The four `@` kinds' lists, as `input/resources/read` returns them.
#[derive(Debug, Clone, Default, PartialEq, Eq, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct InputResources {
    #[serde(default)]
    pub sessions: Vec<InputResourceItem>,
    #[serde(default)]
    pub agents: Vec<InputResourceItem>,
    #[serde(default)]
    pub skills: Vec<InputResourceItem>,
    #[serde(default)]
    pub tools: Vec<InputResourceItem>,
    /// Slash commands' fixed argument value sets; absent on an
    /// older app server, so defaulted.
    #[serde(default)]
    pub commands: Vec<InputCommandSpec>,
    /// Value lists by name, referenced by `InputCommandArgument.values`.
    #[serde(default)]
    pub value_lists: BTreeMap<String, Vec<String>>,
}

impl InputResources {
    pub fn items(&self, kind: AtKind) -> &[InputResourceItem] {
        match kind {
            AtKind::Session => &self.sessions,
            AtKind::Agent => &self.agents,
            AtKind::Skill => &self.skills,
            AtKind::Tool => &self.tools,
        }
    }

    /// The spec of the command named by `head` (leading `/`, any case).
    pub fn command_spec(&self, head: &str) -> Option<&InputCommandSpec> {
        let head = head.to_lowercase();
        self.commands.iter().find(|spec| {
            spec.aliases
                .iter()
                .any(|alias| alias.to_lowercase() == head)
        })
    }

    /// The values of the list `name` references; empty when unknown.
    pub fn value_list(&self, name: &str) -> &[String] {
        self.value_lists.get(name).map_or(&[], Vec::as_slice)
    }
}

/// A typed `@` prefix: the token after `@` up to the query names the kind.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum AtKind {
    Session,
    Agent,
    Skill,
    Tool,
}

impl AtKind {
    /// The token prefix without the `@`, colon included.
    pub fn prefix(self) -> &'static str {
        match self {
            AtKind::Session => "session:",
            AtKind::Agent => "agent:",
            AtKind::Skill => "skill:",
            AtKind::Tool => "tool:",
        }
    }

    /// The kind of a typed `@`-token (`@session:ab` is a session token), or
    /// `None` for a bare `@` or a file path.
    pub fn from_token(token: &str) -> Option<AtKind> {
        let rest = token.strip_prefix('@')?;
        [
            AtKind::Session,
            AtKind::Agent,
            AtKind::Skill,
            AtKind::Tool,
        ]
        .into_iter()
        .find(|kind| rest.starts_with(kind.prefix()))
    }
}

pub enum Event {
    Loaded(InputResources),
    Failed(String),
}

pub fn apply_event(app: &mut App, event: Event) {
    match event {
        Event::Loaded(resources) => {
            app.completion.input_resources = resources;
            crate::completion_manager::refresh(app);
        }
        Event::Failed(message) => {
            tracing::debug!("input/resources/read failed: {message}");
        }
    }
}

/// Fetch the four lists, at session start and once per `@kind:` popup open; a
/// failure just leaves them empty.
pub fn load(app: &App, client: &Arc<Client>, session_id: &str) {
    let client = client.clone();
    let session_id = session_id.to_owned();
    crate::ui_event::spawn(app, async move {
        let params = json!({ "sessionId": session_id });
        match client.request(method::INPUT_RESOURCES_READ, params).await {
            Ok(value) => match serde_json::from_value::<InputResources>(extract(value)) {
                Ok(resources) => Event::Loaded(resources),
                Err(error) => Event::Failed(format!("invalid response: {error}")),
            },
            Err(error) => Event::Failed(format!("{error}")),
        }
    });
}

/// The response payload, unwrapped from the envelope when one is present.
fn extract(value: Value) -> Value {
    match value {
        Value::Object(map) if map.contains_key("result") => map["result"].clone(),
        other => other,
    }
}

#[cfg(test)]
mod tests {
    use super::AtKind;

    #[test]
    fn each_typed_prefix_names_its_kind() {
        assert_eq!(AtKind::from_token("@session:"), Some(AtKind::Session));
        assert_eq!(AtKind::from_token("@session:ab"), Some(AtKind::Session));
        assert_eq!(AtKind::from_token("@agent:rev"), Some(AtKind::Agent));
        assert_eq!(AtKind::from_token("@skill:mem"), Some(AtKind::Skill));
        assert_eq!(AtKind::from_token("@tool:linear."), Some(AtKind::Tool));
    }

    #[test]
    fn a_bare_at_or_a_path_is_not_a_kind() {
        assert_eq!(AtKind::from_token("@"), None);
        assert_eq!(AtKind::from_token("@src/"), None);
        assert_eq!(AtKind::from_token("@sessions:"), None);
        assert_eq!(AtKind::from_token("@session"), None);
        assert_eq!(AtKind::from_token("session:"), None);
    }
}
