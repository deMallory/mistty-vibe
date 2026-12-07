//! MTY-1219 slice 1: the session-peer answers the client gives to the
//! server's session tools, read from the 3.1.5 session store on disk.

use std::path::Path;

use serde_json::{json, Value};

use vibe_rs::server::session_peers::{self, ListParams, ReadParams};

/// Write `text` to `path`, creating parent directories as needed.
fn write(path: &Path, text: &str) {
    std::fs::create_dir_all(path.parent().unwrap()).unwrap();
    std::fs::write(path, text).unwrap();
}

/// One session in the store: a lease, a meta record, and a transcript chunk.
fn session(home: &Path, id: &str, bumped_at: &str, entries: &[(&str, &str, &str)]) {
    let active = home.join("logs/session/active");
    std::fs::create_dir_all(&active).unwrap();
    std::fs::write(active.join(format!("{id}.lock")), "").unwrap();

    let dir = home.join("logs/session/unified").join(id);
    write(
        &dir.join("meta.json"),
        &json!({
            "id": id,
            "title": format!("Session {id}"),
            "start_time": "2026-01-01T00:00:00Z",
            "bumped_at": bumped_at,
            "environment": {"working_directory": format!("/work/{id}")},
        })
        .to_string(),
    );
    write(&dir.join("CURRENT"), r#"{"generation": "g1"}"#);
    write(
        &dir.join("generations/g1/manifest.json"),
        r#"{"projection_state": {"chunks": ["a"]}}"#,
    );
    let entries: Vec<Value> = entries
        .iter()
        .enumerate()
        .map(|(index, (entry_id, role, text))| {
            json!({
                "id": entry_id,
                "createdAt": format!("2026-01-01T00:0{index}:00Z"),
                "role": role,
                "content": [{"text": text}],
            })
        })
        .collect();
    write(
        &dir.join("chunks/a.json"),
        &serde_json::to_string(&entries).unwrap(),
    );
}

/// Two live sessions plus one closed one; the closed one has no lease.
fn store() -> tempfile::TempDir {
    let home = tempfile::tempdir().unwrap();
    session(
        home.path(),
        "old",
        "2026-01-01T00:00:00Z",
        &[("e1", "user", "hello there"), ("e2", "assistant", "hi")],
    );
    session(
        home.path(),
        "new",
        "2026-02-02T00:00:00Z",
        &[
            ("e3", "user", "first question"),
            ("e4", "assistant", "an answer"),
            ("e5", "tool", "tool output"),
        ],
    );
    session(
        home.path(),
        "closed",
        "2026-03-03T00:00:00Z",
        &[("e6", "user", "bye")],
    );
    std::fs::remove_file(home.path().join("logs/session/active/closed.lock")).unwrap();
    home
}

fn list_params(limit: usize) -> ListParams {
    ListParams {
        session_ids: None,
        statuses: None,
        limit,
        cursor: None,
    }
}

#[test]
fn enabled_is_off_by_default_and_reads_the_registered_key() {
    let home = tempfile::tempdir().unwrap();
    // No config file at all: off.
    assert!(!session_peers::enabled(home.path()));
    // A config without the key: off.
    write(
        &home.path().join("config.toml"),
        "[theme]\nname = \"al-pit\"\n",
    );
    assert!(!session_peers::enabled(home.path()));
    // The key set to false: off.
    write(
        &home.path().join("config.toml"),
        "[session_peers]\nenabled = false\n",
    );
    assert!(!session_peers::enabled(home.path()));
    // The key set to true: on.
    write(
        &home.path().join("config.toml"),
        "[session_peers]\nenabled = true\n",
    );
    assert!(session_peers::enabled(home.path()));
}

#[test]
fn list_reports_live_sessions_newest_first_and_skips_the_caller() {
    let home = store();
    let result = session_peers::list(home.path(), &list_params(10), Some("old"));
    let sessions = result["sessions"].as_array().unwrap();
    assert_eq!(
        sessions.len(),
        1,
        "the caller and the closed session are out"
    );
    assert_eq!(sessions[0]["sessionId"], "new");
    assert_eq!(sessions[0]["status"], "idle");
    assert_eq!(sessions[0]["title"], "Session new");
    assert_eq!(sessions[0]["cwd"], "/work/new");
    assert_eq!(sessions[0]["updatedAt"], "2026-02-02T00:00:00Z");
}

#[test]
fn list_marks_named_non_live_sessions_not_found() {
    let home = store();
    let params = ListParams {
        session_ids: Some(vec!["new".into(), "closed".into(), "old".into()]),
        statuses: None,
        limit: 10,
        cursor: None,
    };
    let result = session_peers::list(home.path(), &params, None);
    let sessions = result["sessions"].as_array().unwrap();
    assert_eq!(sessions.len(), 2);
    assert_eq!(result["notFound"], json!(["closed"]));
}

#[test]
fn list_filters_by_status_and_pages_with_next_cursor() {
    let home = store();
    // No session is ever "working" in slice 1, so the filter empties the page.
    let mut params = list_params(10);
    params.statuses = Some(vec!["working".into()]);
    let result = session_peers::list(home.path(), &params, None);
    assert_eq!(result["sessions"].as_array().unwrap().len(), 0);

    // Paging walks the newest-first order via the nextCursor offset.
    let mut params = list_params(1);
    params.statuses = None;
    let page = session_peers::list(home.path(), &params, None);
    assert_eq!(page["sessions"][0]["sessionId"], "new");
    assert_eq!(page["nextCursor"], "1");
    params.cursor = Some("1".into());
    let page = session_peers::list(home.path(), &params, None);
    assert_eq!(page["sessions"][0]["sessionId"], "old");
    assert!(
        page.get("nextCursor").is_none(),
        "the last page has no cursor"
    );
}

#[test]
fn read_returns_the_latest_page_and_pages_backwards() {
    let home = store();
    let params = ReadParams {
        target_session_id: "new".into(),
        limit: 1,
        cursor: None,
        include_tool_calls: false,
        max_message_chars: 100,
    };
    let result = session_peers::read(home.path(), &params);
    assert_eq!(result["sessionId"], "new");
    assert_eq!(result["title"], "Session new");
    let messages = result["messages"].as_array().unwrap();
    assert_eq!(messages.len(), 1);
    assert_eq!(messages[0]["text"], "an answer");
    assert_eq!(result["nextCursor"], "1");

    let params = ReadParams {
        cursor: Some("1".into()),
        ..params
    };
    let result = session_peers::read(home.path(), &params);
    let messages = result["messages"].as_array().unwrap();
    assert_eq!(messages.len(), 1);
    assert_eq!(messages[0]["text"], "first question");
    assert!(result.get("nextCursor").is_none());
}

#[test]
fn read_keeps_tool_calls_only_when_asked_and_cuts_long_texts() {
    let home = store();
    let mut params = ReadParams {
        target_session_id: "new".into(),
        limit: 10,
        cursor: None,
        include_tool_calls: true,
        max_message_chars: 5,
    };
    let result = session_peers::read(home.path(), &params);
    let messages = result["messages"].as_array().unwrap();
    assert_eq!(messages.len(), 3, "the tool entry is included when asked");
    assert_eq!(messages[2]["role"], "tool");
    assert_eq!(messages[0]["text"], "first ... (cut)");

    params.include_tool_calls = false;
    params.max_message_chars = 100;
    let result = session_peers::read(home.path(), &params);
    let messages = result["messages"].as_array().unwrap();
    assert_eq!(messages.len(), 2, "the tool entry is dropped by default");
}

#[test]
fn read_of_an_unknown_session_answers_idle_without_messages() {
    let home = store();
    let params = ReadParams {
        target_session_id: "missing".into(),
        limit: 2,
        cursor: None,
        include_tool_calls: false,
        max_message_chars: 100,
    };
    let result = session_peers::read(home.path(), &params);
    assert_eq!(result["sessionId"], "missing");
    assert_eq!(result["status"], "idle");
    assert!(result.get("title").is_none());
    assert!(result.get("messages").is_none());
}

#[test]
fn answer_refuses_send_and_ignores_non_peer_methods() {
    // The send refusal is the frame slice 1 must always give.
    let frame = session_peers::answer(7, "session/peer/send", Some(json!({})), None).unwrap();
    let frame: Value = serde_json::from_str(&frame).unwrap();
    assert_eq!(frame["jsonrpc"], "2.0");
    assert_eq!(frame["id"], 7);
    assert_eq!(frame["error"]["code"], "forbidden");
    assert!(frame["error"]["message"]
        .as_str()
        .unwrap()
        .contains("not enabled"));

    // Anything that is not a peer request is not this module's to answer.
    assert!(session_peers::answer(8, "callback/call", None, None).is_none());
    assert!(session_peers::answer(9, "session/nope", None, None).is_none());
}

#[tokio::test]
async fn set_session_id_keeps_the_client_session_handle_in_step() {
    use std::sync::Arc;

    use vibe_rs::app::App;

    let client = Arc::new(vibe_rs::server::Client::stub());
    let mut app = App::default();
    app.credential_client = Some(client.clone());
    app.set_session_id("s1".into());
    assert_eq!(client.active_session().as_deref(), Some("s1"));
    // A session switch moves the handle too, so the caller is excluded
    // from the peer answers after a resume or an adopt.
    app.set_session_id("s2".into());
    assert_eq!(client.active_session().as_deref(), Some("s2"));
}
