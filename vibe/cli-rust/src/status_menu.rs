//! The statusline menu: Alt+G or a bare click on the bottom bar opens it; while
//! open it owns every key and paste, and any key closes it (MTY-1252).

use crate::app::{App, BarClick};
use crate::hints::{self, action, key, Hint};
use crate::utils::text::format_compact_count;

/// Open the menu.
pub fn open(app: &mut App) {
    app.status_menu.open = true;
    app.status_menu.bar_click = None;
}

/// Close the menu.
pub fn close(app: &mut App) {
    app.status_menu.open = false;
    app.status_menu.bar_click = None;
}

/// Toggle the menu flag; the bar click path records its cell via
/// `toggle_from_bar` instead.
pub fn toggle(app: &mut App) {
    app.status_menu.open = !app.status_menu.open;
}

/// Toggle the menu from a bare click on the bar cell `at`, recording the menu
/// state from before the click so a chained second press can restore it.
pub fn toggle_from_bar(app: &mut App, at: (u16, u16)) {
    let was_open = app.status_menu.open;
    app.status_menu.open = !was_open;
    app.status_menu.bar_click = Some(BarClick { at, was_open });
}

/// The menu's `i open` hint: the `i` key or a click on it opens the info modal.
pub const INFO_HINT: Hint = ("i", action::OPEN);

/// The menu's key hints: `i` opens the info modal, Alt+G and Esc close it,
/// `esc` shown last (vibe-tui-controls).
pub fn hints() -> Vec<Hint> {
    vec![INFO_HINT, (key::ALT_G, action::CLOSE), hints::CLOSE]
}

/// The menu's rows: a label and its value; a row whose datum is unknown drops.
pub fn rows(app: &App) -> Vec<(&'static str, String)> {
    let mut rows: Vec<(&'static str, String)> = Vec::new();
    let policy = crate::agents::indicator_policy_name(
        crate::agents::displayed(app),
        crate::agents::bypass_tool_permissions(app),
    );
    let agent = match crate::agents::indicator_agent_name(app) {
        Some(name) if !policy.is_empty() => format!("{name} · {policy}"),
        Some(name) => name,
        None => policy,
    };
    if !agent.is_empty() {
        rows.push(("agent", agent));
    }
    if !app.model_picker.current_model.is_empty() {
        rows.push(("model", app.model_picker.current_model.clone()));
    }
    if !app.thinking_picker.current_level.is_empty() {
        rows.push(("thinking", app.thinking_picker.current_level.clone()));
    }
    if let Some(cwd) = app.session.cwd.as_deref() {
        rows.push(("cwd", crate::utils::paths::collapse_home(cwd)));
    }
    if let Some(id) = app.session.session_id.as_deref() {
        rows.push(("session", id.to_owned()));
        rows.push(("cost", format!("${:.2}", app.session.stats.cost())));
    }
    let (current, max) = app.session.tokens;
    if max > 0 {
        rows.push((
            "context",
            format!(
                "{} / {} ({}%)",
                format_compact_count(current),
                format_compact_count(max),
                (current * 100 + max / 2) / max
            ),
        ));
    }
    let total = app.session.stats.total_tokens();
    if total > 0 {
        rows.push(("tokens", format_compact_count(total)));
    }
    rows.push(("pid", pid().to_string()));
    rows
}

/// The client pid, fixed at 0 under replay so captures do not vary per machine.
fn pid() -> u32 {
    if crate::utils::is_replaying() {
        0
    } else {
        std::process::id()
    }
}
