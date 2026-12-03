//! The client half of `capabilities.sessionPeers` (, slice 1).
//!
//! The TUI advertises the capability only when the user turned it on: the
//! `[session_peers] enabled` key in `$VIBE_HOME/config.toml` defaults off
//! (a key the Python config model declares, so the server stores it without
//! the unknown-setting warning), and with it off the wire is unchanged and
//! the server never offers the session tools. When the server's session tools
//! run, it asks this client about the other sessions it can see; slice 1
//! answers from the 3.1.5 session store on disk alone:
//!
//! * `session/peer/list`: the sessions whose lease file
//!   (`<home>/logs/session/active/<id>.lock`) a live process holds, newest
//!   activity first, minus the calling session. A lease file counts as live;
//!   the harness sweeps a dead process's lease.
//! * `session/peer/read`: a session's saved transcript, paged from the end,
//!   from the store the fork's mistty-sessions plugin reads
//!   (`unified/<id>/`: `meta.json`, `CURRENT`, `generations/<g>/manifest.json`,
//!   `chunks/<n>.json`). Both live and closed sessions read.
//! * `session/peer/send`: refused. Steering another session needs an opt-in
//!   per target and a delivery channel; both come in a later slice, so the
//!   model is told to ask the user instead.
//!
//! A session's own status is `idle` here: which of the live sessions is
//! actually working needs the owning server, a later slice. The store is only
//! read, never written; an unreadable session is skipped, never an error.

use std::path::Path;

use serde::Deserialize;
use serde_json::{json, Value};

/// The `[session_peers] enabled` key in `<home>/config.toml`, default off.
pub fn enabled(home: &Path) -> bool {
    let Ok(text) = std::fs::read_to_string(home.join("config.toml")) else {
        return false;
    };
    let Ok(document) = text.parse::<toml_edit::DocumentMut>() else {
        return false;
    };
    document
        .get("session_peers")
        .and_then(toml_edit::Item::as_table)
        .and_then(|table| table.get("enabled"))
        .and_then(|value| value.as_bool())
        .unwrap_or(false)
}

/// Whether `initialize` should advertise the capability: the setting turned
/// on in this client's home. One helper serves the TUI and the headless runs.
pub fn advertised() -> bool {
    crate::utils::paths::vibe_home()
        .map(|home| enabled(&home))
        .unwrap_or(false)
}

/// The response frame to one `session/peer/*` request, ready for the writer;
/// `None` when `method` is not a peer request.
pub fn answer(
    id: u64,
    method: &str,
    params: Option<Value>,
    caller: Option<&str>,
) -> Option<String> {
    match method {
        super::server_method::SESSION_PEER_LIST => {
            let result = params
                .and_then(|params| serde_json::from_value::<ListParams>(params).ok())
                .map(|params| list(&store_home(), &params, caller));
            Some(frame(id, result))
        }
        super::server_method::SESSION_PEER_READ => {
            let result = params
                .and_then(|params| serde_json::from_value::<ReadParams>(params).ok())
                .map(|params| read(&store_home(), &params));
            Some(frame(id, result))
        }
        super::server_method::SESSION_PEER_SEND => Some(error_frame(
            id,
            "Sending into another session is not enabled on this client. Ask the user to type the message into that session instead.",
        )),
        _ => None,
    }
}

fn store_home() -> std::path::PathBuf {
    crate::utils::paths::vibe_home().unwrap_or_default()
}

fn frame(id: u64, result: Option<Value>) -> String {
    let response = match result {
        Some(result) => json!({"jsonrpc": "2.0", "id": id, "result": result}),
        None => json!({
            "jsonrpc": "2.0",
            "id": id,
            "error": {"code": "internal_error", "message": "The client could not read the session store."},
        }),
    };
    serde_json::to_string(&response).unwrap_or_default()
}

fn error_frame(id: u64, message: &str) -> String {
    let response = json!({
        "jsonrpc": "2.0",
        "id": id,
        "error": {"code": "forbidden", "message": message},
    });
    serde_json::to_string(&response).unwrap_or_default()
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct ListParams {
    pub session_ids: Option<Vec<String>>,
    pub statuses: Option<Vec<String>>,
    pub limit: usize,
    pub cursor: Option<String>,
}

/// The live sessions of the store, newest activity first, minus the caller.
pub fn list(home: &Path, params: &ListParams, caller: Option<&str>) -> Value {
    let live = live_session_ids(home);
    let mut not_found: Vec<String> = Vec::new();
    let mut rows: Vec<(String, Value)> = Vec::new();
    let mut add = |id: &str, not_found: &mut Vec<String>| match summary(home, id) {
        Some(row) => rows.push((meta_updated(home, id), row)),
        None => not_found.push(id.to_owned()),
    };
    match &params.session_ids {
        None => {
            for id in unified_session_ids(home) {
                if live.contains(&id) && Some(id.as_str()) != caller {
                    add(&id, &mut not_found);
                }
            }
        }
        Some(ids) => {
            for id in ids {
                if Some(id.as_str()) == caller {
                    continue;
                }
                if !live.contains(id) {
                    not_found.push(id.clone());
                    continue;
                }
                add(id, &mut not_found);
            }
        }
    }
    rows.retain(|(_, row)| {
        params
            .statuses
            .as_ref()
            .map_or(true, |statuses| {
                statuses.iter().any(|status| row["status"] == *status)
            })
    });
    rows.sort_by(|(a, _), (b, _)| b.cmp(a));
    let total = rows.len();
    let offset = params
        .cursor
        .as_deref()
        .and_then(|cursor| cursor.parse::<usize>().ok())
        .unwrap_or(0)
        .min(total);
    let take = params.limit.max(1);
    let page: Vec<Value> = rows
        .iter()
        .skip(offset)
        .take(take)
        .map(|(_, row)| row.clone())
        .collect();
    let mut result = json!({"sessions": page, "notFound": not_found});
    if offset + take < total {
        result["nextCursor"] = Value::from((offset + take).to_string());
    }
    result
}

fn unified_session_ids(home: &Path) -> impl Iterator<Item = String> {
    let entries = std::fs::read_dir(store_root(home).join("unified"));
    entries
        .into_iter()
        .flatten()
        .flatten()
        .filter(|entry| entry.file_type().is_ok_and(|kind| kind.is_dir()))
        .filter_map(|entry| entry.file_name().into_string().ok())
}

/// The sessions whose lease file a live process holds.
fn live_session_ids(home: &Path) -> std::collections::HashSet<String> {
    let entries = std::fs::read_dir(store_root(home).join("active"));
    entries
        .into_iter()
        .flatten()
        .flatten()
        .filter_map(|entry| entry.file_name().into_string().ok())
        .filter(|name| name.ends_with(".lock"))
        .map(|name| name.trim_end_matches(".lock").to_owned())
        .collect()
}

fn store_root(home: &Path) -> std::path::PathBuf {
    home.join("logs").join("session")
}

fn unified_dir(home: &Path, id: &str) -> std::path::PathBuf {
    store_root(home).join("unified").join(id)
}

fn session_meta(home: &Path, id: &str) -> Option<Value> {
    let text = std::fs::read_to_string(unified_dir(home, id).join("meta.json")).ok()?;
    serde_json::from_str(&text).ok()
}

fn summary(home: &Path, id: &str) -> Option<Value> {
    let meta = session_meta(home, id)?;
    let mut row = json!({"sessionId": id, "status": "idle"});
    if let Some(title) = meta.get("title").and_then(Value::as_str) {
        row["title"] = Value::from(title);
    }
    if let Some(updated) = updated(&meta) {
        row["updatedAt"] = Value::from(updated);
    }
    if let Some(cwd) = meta
        .pointer("/environment/working_directory")
        .and_then(Value::as_str)
    {
        row["cwd"] = Value::from(cwd);
    }
    Some(row)
}

/// A meta record's last-activity time: `bumped_at`, else `end_time`, else
/// `start_time`, as the store's ISO text.
fn updated(meta: &Value) -> Option<&str> {
    ["bumped_at", "end_time", "start_time"]
        .iter()
        .find_map(|key| meta.get(*key).and_then(Value::as_str))
}

fn meta_updated(home: &Path, id: &str) -> String {
    session_meta(home, id)
        .as_ref()
        .and_then(updated)
        .unwrap_or_default()
        .to_owned()
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct ReadParams {
    pub target_session_id: String,
    pub limit: usize,
    pub cursor: Option<String>,
    #[serde(default)]
    pub include_tool_calls: bool,
    pub max_message_chars: usize,
}

/// One session's saved transcript, the latest page first.
pub fn read(home: &Path, params: &ReadParams) -> Value {
    let mut result = json!({"sessionId": params.target_session_id, "status": "idle"});
    let Some(meta) = session_meta(home, &params.target_session_id) else {
        return result;
    };
    if let Some(title) = meta.get("title").and_then(Value::as_str) {
        result["title"] = Value::from(title);
    }
    let mut messages = transcript(&unified_dir(home, &params.target_session_id));
    if !params.include_tool_calls {
        messages.retain(|entry| {
            matches!(entry["role"].as_str(), Some("user") | Some("assistant"))
        });
    }
    // The latest page unless `cursor` asks for the one before an earlier page.
    let end = params
        .cursor
        .as_deref()
        .and_then(|cursor| cursor.parse::<usize>().ok())
        .unwrap_or(messages.len())
        .min(messages.len());
    let start = end.saturating_sub(params.limit.max(1));
    let page: Vec<Value> = messages[start..end]
        .iter()
        .map(|entry| message(entry, params.max_message_chars))
        .collect();
    result["messages"] = Value::from(page);
    if start > 0 {
        result["nextCursor"] = Value::from(start.to_string());
    }
    result
}

/// The store's projection entries for one session, oldest first.
fn transcript(dir: &Path) -> Vec<Value> {
    let Ok(current) = std::fs::read_to_string(dir.join("CURRENT")) else {
        return Vec::new();
    };
    let Ok(current) = serde_json::from_str::<Value>(&current) else {
        return Vec::new();
    };
    let Some(generation) = current.get("generation").and_then(Value::as_str) else {
        return Vec::new();
    };
    let manifest = std::fs::read_to_string(
        dir.join("generations")
            .join(generation)
            .join("manifest.json"),
    )
    .ok()
    .and_then(|text| serde_json::from_str::<Value>(&text).ok());
    let Some(chunks) = manifest
        .as_ref()
        .and_then(|manifest| manifest.pointer("/projection_state/chunks"))
        .and_then(Value::as_array)
    else {
        return Vec::new();
    };
    let mut entries: Vec<Value> = Vec::new();
    let mut seen: std::collections::HashSet<String> = std::collections::HashSet::new();
    for chunk in chunks {
        let Some(name) = chunk.as_str() else { continue };
        let Ok(text) =
            std::fs::read_to_string(dir.join("chunks").join(format!("{name}.json")))
        else {
            continue;
        };
        let Ok(chunk) = serde_json::from_str::<Vec<Value>>(&text) else {
            continue;
        };
        for entry in chunk {
            let Some(id) = entry.get("id").and_then(Value::as_str) else {
                continue;
            };
            if seen.contains(id) {
                continue;
            }
            seen.insert(id.to_owned());
            entries.push(entry);
        }
    }
    entries.sort_by_key(|entry| {
        entry
            .get("createdAt")
            .and_then(Value::as_str)
            .unwrap_or_default()
            .to_owned()
    });
    entries
}

fn message(entry: &Value, max_chars: usize) -> Value {
    let role = entry
        .get("role")
        .and_then(Value::as_str)
        .unwrap_or("assistant");
    let mut text = String::new();
    if let Some(parts) = entry.get("content").and_then(Value::as_array) {
        let texts: Vec<&str> = parts
            .iter()
            .filter_map(|part| part.get("text").and_then(Value::as_str))
            .collect();
        text = texts.join("\n");
    }
    if text.chars().count() > max_chars {
        let cut: String = text.chars().take(max_chars).collect();
        text = format!("{cut} ... (cut)");
    }
    json!({"role": role, "text": text})
}
