//! `vibe workers`: idle sessions on one multiplexed app-server, steered by peer messages.

use std::io::IsTerminal;

use anyhow::{Context, Result};
use serde_json::{json, Value};
use tokio::sync::mpsc;

use crate::cli::OutputFormat;
use crate::headless_output::Output;
use crate::server::{
    method, notification, signal, AgentConfig, Client, ClientCapabilities, ClientInfo, Connected,
    InitializeParams, Launch, MuxClient, Notification, SessionStartParams, CALLBACK_KINDS,
};
use tail::WorkerEvent;

pub mod tail;
pub mod view;

/// The history page `session/start` returns; a worker never reads it.
const HISTORY_LIMIT: u32 = 1;

pub struct WorkerOptions {
    pub count: usize,
    pub model: Option<String>,
    pub thinking: Option<String>,
    pub title: String,
    pub prompt: Option<String>,
}

/// Start the workers, then show them on screen in a terminal, else report them
/// and their turns as JSON lines, until a stop signal or the app-server ends;
/// the process's exit code.
pub async fn run(options: WorkerOptions, launch: Launch, cwd: Option<String>) -> u8 {
    let mut shutdown = match signal::install() {
        Ok(shutdown) => shutdown,
        Err(error) => return fail(&error),
    };
    let mux = match MuxClient::spawn(&launch) {
        Ok(mux) => mux,
        Err(error) => return fail(&error),
    };
    let starts = (1..=options.count).map(|index| {
        let secret = (index == 1).then(|| mux.launch_secret()).flatten();
        start(&mux, &options, index, cwd.clone(), secret)
    });
    let started = futures::future::join_all(starts).await;
    let (events, events_rx) = mpsc::unbounded_channel();
    let mut held = Vec::with_capacity(options.count);
    let mut workers = Vec::with_capacity(options.count);
    for (index, started) in (1..=options.count).zip(started) {
        let (connected, session_id) = match started {
            Ok(started) => started,
            Err(error) => {
                drop(held);
                mux.shutdown().await;
                return fail(&error.context(format!("start worker {index}")));
            }
        };
        workers.push(view::Worker {
            title: title(&options, index),
            session_id,
        });
        let Connected {
            client,
            connection,
            notifications,
        } = connected;
        crate::work::spawn_daemon(relay(index, notifications, events.clone()));
        held.push((client, connection));
    }
    drop(events);
    let code = if std::io::stdout().is_terminal() {
        view::run(&workers, &mut shutdown, events_rx).await
    } else {
        report(&workers, &mut shutdown, events_rx).await
    };
    drop(held);
    mux.shutdown().await;
    code
}

async fn report(
    workers: &[view::Worker],
    shutdown: &mut signal::ShutdownSignal,
    mut events: mpsc::UnboundedReceiver<(usize, WorkerEvent)>,
) -> u8 {
    for (index, worker) in (1..).zip(workers) {
        let (session_id, title) = (&worker.session_id, &worker.title);
        print(json!({"worker": index, "sessionId": session_id, "title": title}));
    }
    loop {
        let (index, event) = tokio::select! {
            _ = shutdown.wait() => return 0,
            event = events.recv() => match event {
                Some(event) => event,
                None => return 1,
            },
        };
        print(match event {
            WorkerEvent::Started(turn) => {
                json!({"worker": index, "turn": turn, "event": "started"})
            }
            WorkerEvent::Completed(turn) => {
                json!({"worker": index, "turn": turn, "event": "completed"})
            }
            WorkerEvent::Ended => json!({"worker": index, "event": "ended"}),
            WorkerEvent::Entry(_) => continue,
        });
    }
}

fn title(options: &WorkerOptions, index: usize) -> String {
    format!("{} {index}", options.title)
}

/// Open one worker: initialize its channel as the TUI does, so a TUI
/// orchestrator owns it too, then start and name its session.
async fn start(
    mux: &MuxClient,
    options: &WorkerOptions,
    index: usize,
    cwd: Option<String>,
    launch_secret: Option<String>,
) -> Result<(Connected, String)> {
    let mut connected = mux.open_session_channel();
    let client = &connected.client;
    client.set_deny_callbacks(true);
    initialize(client, launch_secret).await?;
    let params = SessionStartParams {
        agent_config: agent_config(cwd),
        history_limit: HISTORY_LIMIT,
        model: options.model.clone(),
        reasoning_effort: options.thinking.clone(),
        session_only: options.model.is_some() || options.thinking.is_some(),
        kind: None,
        session_id: None,
    };
    let started = client
        .request(method::SESSION_START, serde_json::to_value(&params)?)
        .await?;
    let session_id = started
        .pointer("/state/session/id")
        .and_then(Value::as_str)
        .context("session/start response missing session id")?
        .to_owned();
    client.set_active_session(&session_id).await;
    client
        .request(method::SESSION_READY_WAIT, json!({"sessionId": session_id}))
        .await?;
    let name = title(options, index);
    client
        .request(
            method::SESSION_RENAME,
            json!({"sessionId": session_id, "title": name}),
        )
        .await?;
    // Peers find only sessions with a transcript, so each worker says one word.
    let primer = options.prompt.clone().unwrap_or_else(|| format!(
        "You are {name}. An orchestrator will send you tasks; until then, reply with one word: ready."
    ));
    let turn = client
        .request(
            method::TURN_START,
            json!({"sessionId": session_id, "message": [{"type": "text", "text": primer}]}),
        )
        .await?;
    let turn = turn.pointer("/turn/id").cloned();
    while let Some(note) = connected.notifications.recv().await {
        if note.method == notification::TURN_COMPLETED
            && note.params.pointer("/turn/id").cloned() == turn
        {
            return Ok((connected, session_id));
        }
    }
    anyhow::bail!("the app-server ended before the primer turn did")
}

async fn initialize(client: &Client, launch_secret: Option<String>) -> Result<()> {
    let init = InitializeParams {
        client_info: ClientInfo {
            name: "vibe_workers".into(),
            // The owner key compares entrypoints: a TUI orchestrator steers
            // only sessions opened as `cli`.
            entrypoint: Some("cli".into()),
            version: env!("CARGO_PKG_VERSION").into(),
            title: Some("Vibe workers".into()),
            terminal_emulator: crate::terminal_detect::detect().into(),
        },
        capabilities: ClientCapabilities {
            callback_kinds: CALLBACK_KINDS.iter().map(|k| (*k).into()).collect(),
            session_peers: true,
            ..Default::default()
        },
        launch_secret,
    };
    client
        .request(method::INITIALIZE, serde_json::to_value(&init)?)
        .await?;
    client.notify(method::INITIALIZED, json!({})).await
}

/// No one answers a worker: it approves its own tools, and a call that holds
/// (a push, an amend, a merge) is denied instead of approved.
fn agent_config(cwd: Option<String>) -> AgentConfig {
    AgentConfig {
        cwd,
        auto_approve: true,
        disabled_tools: crate::headless::build_disabled_tools(&[]),
        headless: true,
        ..Default::default()
    }
}

/// Pass on a worker's turn starts and ends and its settled entries; drain the
/// rest, which the channel would otherwise block on.
async fn relay(
    index: usize,
    mut notifications: mpsc::Receiver<Notification>,
    events: mpsc::UnboundedSender<(usize, WorkerEvent)>,
) {
    let mut last_started = None;
    let mut entries = Output::new(OutputFormat::Streaming);
    while let Some(note) = notifications.recv().await {
        let turn = note.params.pointer("/turn/id").cloned().unwrap_or_default();
        let event = match note.method.as_str() {
            // A turn a peer starts is announced twice, once accepted, once running.
            notification::TURN_STARTED if last_started.as_ref() == Some(&turn) => continue,
            notification::TURN_STARTED => {
                last_started = Some(turn.clone());
                WorkerEvent::Started(turn)
            }
            notification::TURN_COMPLETED => WorkerEvent::Completed(turn),
            notification::HISTORY_ENTRY_ADDED | notification::HISTORY_ENTRY_UPDATED => {
                match entries.consume_entry(&note.params) {
                    Ok(Some(entry)) => WorkerEvent::Entry(entry),
                    Ok(None) => continue,
                    // Too many entries never settled: forget them rather than stop the tail.
                    Err(_) => {
                        entries = Output::new(OutputFormat::Streaming);
                        continue;
                    }
                }
            }
            _ => continue,
        };
        if events.send((index, event)).is_err() {
            return;
        }
    }
    let _ = events.send((index, WorkerEvent::Ended));
}

fn print(value: Value) {
    println!("{value}");
}

fn fail(error: &anyhow::Error) -> u8 {
    eprintln!("Error: {error:#}");
    1
}
