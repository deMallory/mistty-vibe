//! `/plugins manage`: every installed plugin, toggled on or off in the user's config.

use std::sync::Arc;

use serde_json::{json, Value};

use super::{request, rows, Event};
use crate::app::{App, Severity};
use crate::server::request_error::describe;
use crate::server::{method, Client, LocalPlugin};

pub const NONE_INSTALLED: &str = "No plugins are installed.";

/// Read every installed plugin, then open the browser on them.
pub fn show(app: &mut App, client: &Arc<Client>) {
    let params = project(app);
    request::spawn(app, client, |client, _| async move {
        Event::Listed(list(&client, params).await)
    });
}

async fn list(client: &Client, params: Value) -> Result<Vec<LocalPlugin>, String> {
    let value = client
        .request(method::PLUGINS_LOCAL_LIST, params)
        .await
        .map_err(|error| describe(&error))?;
    let plugins = value.get("plugins").cloned().unwrap_or_else(|| json!([]));
    serde_json::from_value(plugins).map_err(|error| error.to_string())
}

/// Flip the highlighted plugin, then reload the session so the switch applies now.
pub fn toggle(app: &mut App, client: &Arc<Client>) {
    let Some(plugin) = rows::selected_local(&app.plugins).cloned() else {
        return;
    };
    if let Some(reason) = refusal(&plugin) {
        crate::ui::notice::show(app, Severity::Warning, &reason, 4);
        return;
    }
    if app.plugins.reloading {
        return;
    }
    let mut params = project(app);
    params["name"] = json!(plugin.name);
    params["enabled"] = json!(!plugin.enabled);
    let folder = request::Folder::of(app);
    app.plugins.reloading = request::spawn(app, client, |client, session_id| async move {
        match client
            .request(method::PLUGINS_LOCAL_SET_ENABLED, params)
            .await
        {
            Err(error) => Event::Toggled(Err(describe(&error)), None),
            Ok(answer) => {
                let plugin = answer.get("plugin").cloned().unwrap_or_default();
                let toggled = serde_json::from_value(plugin).map_err(|error| error.to_string());
                let reload = request::reload(&client, &session_id, &folder).await;
                Event::Toggled(toggled, Some(Box::new(reload)))
            }
        }
    });
}

/// Why a plugin cannot be toggled here, or `None` when it can.
pub fn refusal(plugin: &LocalPlugin) -> Option<String> {
    if plugin.required {
        return Some(format!("{} is part of Vibe and stays on", plugin.name));
    }
    plugin
        .locked
        .then(|| format!("{} is fixed by another config layer", plugin.name))
}

/// Swap the toggled plugin's row for the server's answer.
pub fn replace(app: &mut App, plugin: LocalPlugin) {
    if let Some(row) = app
        .plugins
        .manage
        .as_mut()
        .and_then(|plugins| plugins.iter_mut().find(|row| row.name == plugin.name))
    {
        *row = plugin;
    }
}

/// Whether the case-folded query matches the name or description.
pub fn matches(plugin: &LocalPlugin, query: &str) -> bool {
    query.is_empty()
        || caseless::default_case_fold_str(&format!("{} {}", plugin.name, plugin.description))
            .contains(query)
}

/// The session's folder, so project plugins and project config count as in a session there.
fn project(app: &App) -> Value {
    match &app.session.cwd {
        Some(cwd) => json!({"projectRoot": cwd}),
        None => json!({}),
    }
}
