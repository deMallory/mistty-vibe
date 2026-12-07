//! `vibe workers` holds idle sessions on one multiplexed app-server and reports their turns.

use std::io::{BufRead, BufReader, Write};
use std::process::{Command, Stdio};
use std::sync::mpsc;
use std::time::Duration;

use crate::common::self_exec::send;
use serde_json::{json, Value};

fn log(line: String) {
    let path = std::env::var_os("FAKE_LOG").unwrap();
    let mut file = std::fs::OpenOptions::new()
        .create(true)
        .append(true)
        .open(path)
        .unwrap();
    writeln!(file, "{line}").unwrap();
}

/// Serves each channel one session `s<channel>`; after channel 2's first turn,
/// a peer starts a turn there, announced twice as the app-server does, with one answer.
#[test]
#[ignore]
fn fake_workers_server() {
    for line in std::io::stdin().lock().lines() {
        let frame: Value = serde_json::from_str(&line.unwrap()).unwrap();
        let channel = frame["channelId"].as_str().unwrap().to_owned();
        if frame.get("open").is_some() {
            log(format!("{channel} open"));
        }
        let message = &frame["message"];
        if message.is_null() {
            send(json!({"channelId": channel, "message": null}));
            continue;
        }
        let Some(method) = message["method"].as_str() else {
            continue;
        };
        log(format!("{channel} {method} {}", message["params"]));
        let note = |method: &str, turn: &str| {
            let params = json!({"sessionId": format!("s{channel}"), "turn": {"id": turn}});
            send(
                json!({"channelId": channel, "message": {"jsonrpc": "2.0", "method": method, "params": params}}),
            );
        };
        let result = match method {
            "session/start" => json!({"state": {"session": {"id": format!("s{channel}")}}}),
            "turn/start" => json!({"turn": {"id": format!("primer-{channel}")}}),
            _ if message.get("id").is_none() => continue,
            _ => json!({}),
        };
        send(
            json!({"channelId": channel, "message": {"jsonrpc": "2.0", "id": message["id"], "result": result}}),
        );
        if method == "turn/start" {
            note("turn/started", &format!("primer-{channel}"));
            note("turn/completed", &format!("primer-{channel}"));
            if channel == "2" {
                note("turn/started", "peer");
                note("turn/started", "peer");
                let entry = json!({"id": "e1", "type": "message", "role": "assistant",
                    "generationStatus": "completed", "content": [{"type": "text", "text": "done"}]});
                let params = json!({"sessionId": "s2", "entry": entry});
                send(
                    json!({"channelId": channel, "message": {"jsonrpc": "2.0", "method": "history/entryAdded", "params": params}}),
                );
                note("turn/completed", "peer");
            }
        }
    }
}

#[test]
fn piped_workers_report_their_sessions_then_each_peer_turn_once_and_stop_on_sigterm() {
    let home = tempfile::tempdir().unwrap();
    let fake_log = home.path().join("fake.log");
    let fake = format!(
        "{} --ignored --exact --nocapture -- {}",
        std::env::current_exe().unwrap().display(),
        test_name!("fake_workers_server")
    );
    let mut child = Command::new(env!("CARGO_BIN_EXE_vibe-rs"))
        .args([
            "workers", "--count", "2", "--model", "flash", "--title", "w",
        ])
        .env("VIBE_HOME", home.path())
        .env("VIBE_APP_SERVER_CMD", fake)
        .env("FAKE_LOG", &fake_log)
        .env_remove("VIBE_CWD")
        .current_dir(home.path())
        .stdout(Stdio::piped())
        .stderr(Stdio::null())
        .spawn()
        .unwrap();
    let stdout = child.stdout.take().unwrap();
    let (tx, lines) = mpsc::channel::<Value>();
    std::thread::spawn(move || {
        for line in BufReader::new(stdout).lines().map_while(Result::ok) {
            let _ = tx.send(serde_json::from_str(&line).unwrap());
        }
    });
    let next = || {
        lines
            .recv_timeout(Duration::from_secs(20))
            .expect("a line from vibe workers")
    };
    let first = [next(), next()];
    assert_eq!(first[0]["title"], "w 1");
    assert_eq!(first[1]["title"], "w 2");
    let steered = first.iter().find(|line| line["sessionId"] == "s2").unwrap()["worker"].clone();
    assert_eq!(
        next(),
        json!({"worker": steered, "turn": "peer", "event": "started"})
    );
    assert_eq!(
        next(),
        json!({"worker": steered, "turn": "peer", "event": "completed"})
    );

    unsafe { libc::kill(child.id() as i32, libc::SIGTERM) };
    assert!(child.wait().unwrap().success());
    let calls = std::fs::read_to_string(&fake_log).unwrap();
    assert!(
        !calls.contains(" open"),
        "a worker channel sent run options:\n{calls}"
    );
    for channel in ["1", "2"] {
        let start = calls
            .lines()
            .find(|line| line.starts_with(&format!("{channel} session/start ")))
            .unwrap();
        assert!(
            start.contains(r#""model":"flash""#) && start.contains(r#""autoApprove":true"#),
            "{start}"
        );
    }
    assert!(calls.contains(r#""entrypoint":"cli""#), "{calls}");
}
