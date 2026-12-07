//! `/tools` hub: the app server's internal tool modules as a list and one
//! scrollable text, plus the local component pantry panel (MTY-1253).
//!
//! The hub tolerates a server without `internal_tools/read` (ADR 0014): the
//! read fails, the answer row says so, and the local pantry module still
//! works. The server method itself lands in a later PR.

use std::sync::Arc;

use crossterm::event::{KeyCode, KeyEvent, KeyModifiers};
use serde::Deserialize;
use serde_json::{json, Value};

use crate::app::App;
use crate::commands::{spawn_session, CommandEvent};
use crate::server::{method, Client};

/// Rows Page Up and Page Down move in a module's text.
const PAGE_ROWS: usize = 10;

/// What a module's open view shows: the server's text, or the local pantry.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Deserialize)]
#[serde(rename_all = "camelCase")]
pub enum ModuleKind {
    #[default]
    Text,
    Pantry,
}

/// One module; every field defaults, so any server version reads (ADR 0014).
#[derive(Clone, Debug, Default, PartialEq, Eq, Deserialize)]
#[serde(rename_all = "camelCase", default)]
pub struct Module {
    pub title: String,
    pub summary: String,
    pub body: String,
    pub kind: ModuleKind,
}

#[derive(Default)]
pub struct State {
    /// While set the modal is up over the screen and owns every key.
    pub open: bool,
    /// A read is on its way; `r` waits for it.
    pub loading: bool,
    pub modules: Vec<Module>,
    /// The highlighted module's index.
    pub selected: usize,
    pub detail_open: bool,
    /// Top row of the open text; the paint clamps it, since only it knows the width.
    pub scroll: usize,
    /// A failed read's answer, painted above the hints; empty paints none.
    pub answer: String,
    /// The pantry module's stories, built on first open and cached.
    pub stories: Option<Vec<crate::ui::pantry::Story>>,
    /// The highlighted story in the pantry panel.
    pub pantry_selected: usize,
}

/// Open the modal on the list and read the modules again.
pub fn open(app: &mut App, client: &Arc<Client>) {
    let hub = &mut app.tools_hub;
    hub.open = true;
    hub.selected = 0;
    hub.scroll = 0;
    hub.detail_open = false;
    hub.answer.clear();
    read(app, client);
}

/// Esc or `q`.
pub fn close(app: &mut App) {
    app.tools_hub.open = false;
}

/// Ask the app server for the modules; the answer lands as `CommandEvent::ToolsHub`.
fn read(app: &mut App, client: &Arc<Client>) {
    if app.session.session_id.is_none() {
        app.tools_hub.loading = false;
        app.tools_hub.answer = "No session attached.".to_owned();
        return;
    }
    // Without the command channel the read stays local, as in tests.
    if app.command_tx.is_none() {
        return;
    }
    app.tools_hub.loading = true;
    spawn_session(app, client, |client, session_id| async move {
        let outcome = client
            .request(
                method::INTERNAL_TOOLS_READ,
                json!({ "sessionId": session_id }),
            )
            .await
            .map_err(|error| error.to_string())
            .and_then(|result| parse(&result));
        CommandEvent::ToolsHub(outcome)
    });
}

/// The answer's modules; a shape without the `modules` key is a failed read.
pub fn parse(result: &Value) -> Result<Vec<Module>, String> {
    let modules = result
        .get("modules")
        .cloned()
        .ok_or_else(|| "the answer has no modules".to_owned())?;
    serde_json::from_value(modules).map_err(|error| error.to_string())
}

/// Adopt a read. A failed one keeps the modules already on screen.
pub fn apply(app: &mut App, outcome: Result<Vec<Module>, String>) {
    let hub = &mut app.tools_hub;
    hub.loading = false;
    match outcome {
        Ok(modules) => {
            hub.modules = modules;
            ensure_local(&mut hub.modules);
            hub.selected = hub.selected.min(hub.modules.len().saturating_sub(1));
            hub.detail_open &= !hub.modules.is_empty();
            hub.answer.clear();
        }
        Err(error) => {
            ensure_local(&mut hub.modules);
            hub.answer = format!("Failed to read the tools: {error}");
        }
    }
}

/// The client-local pantry module, registered after the server's own.
fn pantry_module() -> Module {
    Module {
        title: "Component pantry".to_owned(),
        summary: "the storybook of ported components".to_owned(),
        body: String::new(),
        kind: ModuleKind::Pantry,
    }
}

/// Keep exactly one local pantry module at the list's end.
fn ensure_local(modules: &mut Vec<Module>) {
    modules.retain(|module| module.kind != ModuleKind::Pantry);
    modules.push(pantry_module());
}

/// True while the open module is the local pantry.
pub fn pantry_open(hub: &State) -> bool {
    hub.detail_open
        && hub
            .modules
            .get(hub.selected)
            .is_some_and(|module| module.kind == ModuleKind::Pantry)
}

/// Build the pantry's stories on first use; cached for the modal's life.
pub fn ensure_stories(hub: &mut State) {
    if hub.stories.is_none() {
        hub.stories = Some(crate::ui::pantry::stories());
    }
}

pub fn handle_key(app: &mut App, client: &Arc<Client>, key: KeyEvent) {
    let chorded = key
        .modifiers
        .intersects(KeyModifiers::CONTROL | KeyModifiers::ALT | KeyModifiers::SUPER);
    let detail = app.tools_hub.detail_open;
    match key.code {
        KeyCode::Esc => close(app),
        KeyCode::Char('q') if !chorded => close(app),
        KeyCode::Up => move_by(app, -1),
        KeyCode::Down => move_by(app, 1),
        KeyCode::Char('k') if !chorded => move_by(app, -1),
        KeyCode::Char('j') if !chorded => move_by(app, 1),
        KeyCode::PageUp if detail => page_by(app, -1),
        KeyCode::PageDown if detail => page_by(app, 1),
        KeyCode::Enter if !chorded && !detail && !app.tools_hub.modules.is_empty() => {
            let hub = &mut app.tools_hub;
            let pantry = hub
                .modules
                .get(hub.selected)
                .is_some_and(|module| module.kind == ModuleKind::Pantry);
            if pantry {
                ensure_stories(hub);
                hub.pantry_selected = 0;
            }
            hub.detail_open = true;
            hub.scroll = 0;
        }
        KeyCode::Left | KeyCode::Tab if !chorded && detail => app.tools_hub.detail_open = false,
        KeyCode::Char('r') if !chorded && !app.tools_hub.loading => read(app, client),
        _ => {}
    }
}

/// One step: the story in the pantry, the text scroll, or the highlight in the list.
fn move_by(app: &mut App, step: isize) {
    let hub = &mut app.tools_hub;
    if pantry_open(hub) {
        ensure_stories(hub);
        let last = hub
            .stories
            .as_ref()
            .map_or(0, |stories| stories.len().saturating_sub(1));
        hub.pantry_selected = hub.pantry_selected.saturating_add_signed(step).min(last);
    } else if hub.detail_open {
        hub.scroll = hub.scroll.saturating_add_signed(step);
    } else {
        let last = hub.modules.len().saturating_sub(1);
        hub.selected = hub.selected.saturating_add_signed(step).min(last);
    }
}

/// A page: ten stories in the pantry, ten rows of a module's text.
fn page_by(app: &mut App, step: isize) {
    let hub = &mut app.tools_hub;
    let rows = step * PAGE_ROWS as isize;
    if pantry_open(hub) {
        ensure_stories(hub);
        let last = hub
            .stories
            .as_ref()
            .map_or(0, |stories| stories.len().saturating_sub(1));
        hub.pantry_selected = hub.pantry_selected.saturating_add_signed(rows).min(last);
    } else {
        hub.scroll = hub.scroll.saturating_add_signed(rows);
    }
}
