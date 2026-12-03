//! Keyboard and mouse input for tool approvals.

use std::sync::Arc;

use crossterm::event::{KeyCode, KeyEvent, MouseEvent};

use super::ApprovalOption;
use crate::app::App;
use crate::question_app::input_grace_period;
use crate::selection::RegionId;
use crate::server::Client;

const MOUSE_SCROLL_STEP: usize = 2;

fn option_count(app: &App) -> usize {
    app.approval
        .active
        .as_ref()
        .map(|callback| super::options_for(&callback.detail).len())
        .unwrap_or(0)
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum KeyAction {
    NavigateUp,
    NavigateDown,
    ScrollUp,
    ScrollDown,
    Submit,
    Choose(usize),
}

pub fn handle_key(app: &mut App, client: &Arc<Client>, key: KeyEvent) {
    match key_action(&key, option_count(app)) {
        Some(KeyAction::NavigateUp) => navigate(app, false),
        Some(KeyAction::NavigateDown) => navigate(app, true),
        Some(KeyAction::ScrollUp) => scroll_detail(app, false, app.approval.detail_viewport.max(1)),
        Some(KeyAction::ScrollDown) => {
            scroll_detail(app, true, app.approval.detail_viewport.max(1))
        }
        Some(KeyAction::Submit) => choose(app, client, app.approval.list.selected()),
        Some(KeyAction::Choose(option)) => choose(app, client, option),
        None => {}
    }
}

pub fn key_action(key: &KeyEvent, option_count: usize) -> Option<KeyAction> {
    if !key.modifiers.is_empty() || option_count == 0 {
        return None;
    }
    match key.code {
        KeyCode::Up | KeyCode::Char('k') => Some(KeyAction::NavigateUp),
        KeyCode::Down | KeyCode::Char('j') => Some(KeyAction::NavigateDown),
        KeyCode::PageUp => Some(KeyAction::ScrollUp),
        KeyCode::PageDown => Some(KeyAction::ScrollDown),
        KeyCode::Enter => Some(KeyAction::Submit),
        KeyCode::Char('y') => Some(KeyAction::Choose(0)),
        KeyCode::Char('n') | KeyCode::Esc => Some(KeyAction::Choose(option_count - 1)),
        _ => crate::list_nav::digit(key, option_count).map(KeyAction::Choose),
    }
}

pub fn handle_mouse(app: &mut App, client: &Arc<Client>, event: MouseEvent) {
    if let Some(option) = crate::mouse::option_gesture(app, event, RegionId::BottomApp, |app| {
        &mut app.approval.list
    }) {
        choose(app, client, option);
    }
}

pub fn wheel(app: &mut App, down: bool) {
    scroll_detail(app, down, MOUSE_SCROLL_STEP);
}

fn scroll_detail(app: &mut App, down: bool, amount: usize) {
    let max = app
        .approval
        .detail_rows
        .saturating_sub(app.approval.detail_viewport);
    app.approval.detail_scroll = if down {
        app.approval.detail_scroll.saturating_add(amount).min(max)
    } else {
        app.approval.detail_scroll.saturating_sub(amount)
    };
}

fn navigate(app: &mut App, down: bool) {
    let count = option_count(app);
    app.approval.list.step(down, count, true, |_| true);
}

fn choose(app: &mut App, client: &Arc<Client>, option: usize) {
    if app.approval.responding
        || app
            .approval
            .mount_time
            .is_some_and(|at| crate::clock::since(at) < input_grace_period())
    {
        return;
    }
    let choice = app
        .approval
        .active
        .as_ref()
        .and_then(|callback| super::options_for(&callback.detail).get(option).copied());
    let Some(choice) = choice else {
        return;
    };
    super::respond(app, client, choice);
    // Every deny is a rejection, whichever key sent it.
    if app.approval.responding && matches!(choice, ApprovalOption::Deny) {
        crate::telemetry::user_cancelled_action(app, "reject_approval");
    }
}
