//! Shared slash-command, file-path, plugin and skill-mention completion state.

use std::sync::Arc;

use crate::app::App;
use crate::commands;
use crate::dir_completion;
use crate::input_modes::InputMode;
use crate::input_resources::{AtKind, InputResources};
use crate::server::Client;
use crate::skill::SkillOrigin;
use crate::utils::fuzzy;

mod file_entries;
pub mod plugin_entries;
mod skill_entries;

#[derive(Clone, PartialEq)]
pub struct CompletionEntry {
    pub label: String,
    pub description: String,
    /// Where a skill or plugin row comes from; `None` for built-in commands and files.
    pub origin: Option<Origin>,
}

/// The tag leading a row's description: a skill's origin, or `plugin`.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Origin {
    Skill(SkillOrigin),
    Plugin,
}

impl Origin {
    pub fn label(self) -> &'static str {
        match self {
            Self::Skill(origin) => origin.label(),
            Self::Plugin => "plugin",
        }
    }
}

enum ActiveCompletion {
    Slash,
    CommandArg {
        start: usize,
        end: usize,
    },
    File {
        start: usize,
        end: usize,
    },
    Skill {
        start: usize,
        end: usize,
    },
    Dir {
        start: usize,
        end: usize,
    },
    AtResource {
        kind: AtKind,
        start: usize,
        end: usize,
    },
}

pub fn input_changed(app: &mut App) {
    app.completion.dirs.retry_failed();
    app.completion.dismissed = false;
    app.completion.selected = 0;
    app.completion.scroll = 0;
    app.completion.reveal = false;
    app.completion.picked = false;
    refresh(app);
}

/// Close the popup after history recall: a recalled slash/`@` entry must not reopen the menu, so the next Up/Down keeps recalling; it reopens on the next real edit.
pub fn reset_for_recall(app: &mut App) {
    app.completion.dismissed = true;
    app.completion.entries.clear();
    app.completion.selected = 0;
    app.completion.scroll = 0;
    app.completion.reveal = false;
    app.completion.picked = false;
}

/// The `@kind:` popup flags after a refresh: `(open now, unread re-read owed)`.
/// A popup that was already open owes nothing new; closing clears both.
pub fn at_popup_transition(was_open: bool, is_open: bool, unread: bool) -> (bool, bool) {
    if is_open {
        (true, unread || !was_open)
    } else {
        (false, false)
    }
}

/// Send the one `input/resources/read` an open `@kind:` popup is owed, if any.
/// Until the reply lands the popup keeps showing the older list.
pub fn refresh_input_resources(app: &mut App, client: &Arc<Client>) {
    if !app.completion.at_popup_unread {
        return;
    }
    app.completion.at_popup_unread = false;
    if app.events.is_none() {
        return;
    }
    let Some(session_id) = app.session.session_id.clone() else {
        return;
    };
    crate::input_resources::load(app, client, &session_id);
}

pub fn refresh(app: &mut App) {
    app.chat_input.sync_mentions();
    if app.completion.dismissed {
        app.completion.entries.clear();
        app.completion.at_popup_open = false;
        app.completion.at_popup_unread = false;
        return;
    }
    let active = active(app);
    let at_open = matches!(active, Some(ActiveCompletion::AtResource { .. }));
    let (open, unread) = at_popup_transition(
        app.completion.at_popup_open,
        at_open,
        app.completion.at_popup_unread,
    );
    app.completion.at_popup_open = open;
    app.completion.at_popup_unread = unread;
    // A folder list read for an earlier `/cd` is read again the next time:
    // a folder created meanwhile shows.
    if !matches!(active, Some(ActiveCompletion::Dir { .. })) {
        dir_completion::forget(app);
    }
    if !matches!(active, Some(ActiveCompletion::File { .. })) {
        app.completion.dirs.forget();
    }
    let entries = match active {
        Some(ActiveCompletion::Slash) => slash_entries(app),
        Some(ActiveCompletion::CommandArg { .. }) => command_arg_entries(app),
        Some(ActiveCompletion::File { start, end }) => {
            app.completion.plugins.wanted = true;
            let mut entries = plugin_entries::entries(app, start, end);
            if app.session.startup_config.enable_file_autocomplete {
                entries.extend(file_entries::entries(app, start, end));
            }
            entries
        }
        Some(ActiveCompletion::Skill { start, end }) => skill_entries::entries(app, start, end),
        Some(ActiveCompletion::Dir { start, end }) => dir_completion::entries(app, start, end),
        Some(ActiveCompletion::AtResource { kind, start, end }) => {
            at_resource_entries(app, kind, start, end)
        }
        None => Vec::new(),
    };
    // The highlighted item survives only re-renders that leave the
    // list identical; a caret move that
    // lands on another token rebuilds a different list and restarts at the top.
    if entries != app.completion.entries {
        app.completion.selected = 0;
        app.completion.scroll = 0;
        app.completion.reveal = false;
        app.completion.picked = false;
    }
    app.completion.entries = entries;
}

/// Apply a file-index update not yet seen, so a frame never pairs a ready
/// index with a stale `@` popup. Returns whether one landed.
pub fn sync_files(app: &mut App) -> bool {
    if app.completion.files.take_update() {
        refresh(app);
        return true;
    }
    false
}

pub fn is_open(app: &App) -> bool {
    !app.completion.entries.is_empty()
}

pub fn navigate(app: &mut App, down: bool) {
    let count = app.completion.entries.len();
    if count == 0 {
        return;
    }
    app.completion.selected = if down {
        (app.completion.selected + 1) % count
    } else {
        (app.completion.selected + count - 1) % count
    };
    app.completion.reveal = true;
    app.completion.picked = true;
}

pub fn wheel(app: &mut App, down: bool, delta: usize) {
    app.completion.scroll = if down {
        app.completion.scroll.saturating_add(delta)
    } else {
        app.completion.scroll.saturating_sub(delta)
    };
}

pub fn dismiss(app: &mut App) -> bool {
    if !is_open(app) {
        return false;
    }
    app.completion.dismissed = true;
    app.completion.entries.clear();
    app.completion.dirs.forget();
    true
}

pub fn accept(app: &mut App) -> bool {
    accept_with(app, false)
}

/// Accept the highlighted entry; with `descend`, a folder keeps the popup open on its entries.
fn accept_with(app: &mut App, descend: bool) -> bool {
    let Some(entry) = app.completion.entries.get(app.completion.selected) else {
        return false;
    };
    let mut replacement = entry.label.clone();
    let plugin = entry.origin == Some(Origin::Plugin);
    app.chat_input.sync_mentions();
    match active(app) {
        Some(ActiveCompletion::Slash) => {
            app.chat_input.input = replacement
                .strip_prefix('/')
                .unwrap_or(&replacement)
                .to_owned();
            app.chat_input.cursor = app.chat_input.input.len();
        }
        Some(ActiveCompletion::File { start, end }) if plugin => {
            plugin_entries::insert(app, &replacement, start, end)
        }
        Some(ActiveCompletion::CommandArg { start, end }) => {
            // The argument value replaces the partial token; no trailing space.
            app.chat_input.input.replace_range(start..end, &replacement);
            app.chat_input.cursor = start + replacement.len();
        }
        Some(ActiveCompletion::File { start, end }) => {
            if file_entries::insert(app, &replacement, start, end, descend) {
                return true;
            }
        }
        Some(ActiveCompletion::Skill { start, end }) => {
            let mention_end = start + replacement.len();
            replacement.push(' ');
            app.chat_input.input.replace_range(start..end, &replacement);
            app.chat_input.cursor = start + replacement.len();
            app.chat_input.sync_mentions_at(start);
            app.chat_input.add_mention(start, mention_end);
        }
        Some(ActiveCompletion::AtResource { start, end, .. }) => {
            let mention_end = start + replacement.len();
            replacement.push(' ');
            app.chat_input.input.replace_range(start..end, &replacement);
            app.chat_input.cursor = start + replacement.len();
            app.chat_input.sync_mentions_at(start);
            app.chat_input.add_mention(start, mention_end);
        }
        Some(ActiveCompletion::Dir { start, end }) => {
            dir_completion::insert(app, start, end, &replacement);
            if descend {
                app.chat_input.anchor = None;
                input_changed(app);
                return true;
            }
        }
        None => return false,
    }
    app.chat_input.anchor = None;
    app.completion.dismissed = true;
    app.completion.entries.clear();
    app.completion.selected = 0;
    app.completion.scroll = 0;
    app.completion.picked = false;
    true
}

/// Enter's accept: a typed built-in runs as typed, even one completion hides
/// (`/pr` with its feature off). A `/cd` path that names a folder runs as typed
/// too, unless the arrows picked one: otherwise Enter moves into the folder
/// highlighted.
pub fn accept_on_enter(app: &mut App) -> bool {
    let typed = match active(app) {
        Some(ActiveCompletion::Slash) => {
            commands::parse(&format!("/{}", app.chat_input.input)).is_some()
        }
        // Argument values are suggestions: Enter submits the input as typed,
        // even a free-text objective or server name the list does not hold.
        Some(ActiveCompletion::CommandArg { .. }) => true,
        Some(ActiveCompletion::Dir { start, end }) => {
            !app.completion.picked && dir_completion::names_a_folder(app, start, end)
        }
        // A shell argument like `@types/node` runs as typed unless the arrows picked or it names the highlighted path.
        Some(ActiveCompletion::File { start, end }) => {
            app.chat_input.mode == InputMode::Bash
                && !app.completion.picked
                && !file_entries::names_selected(app, start, end)
        }
        _ => false,
    };
    !typed && accept(app)
}

/// Tab accepts like `accept`, but descends into a folder, and leaves a space after a slash command so its arguments (and hint) follow.
pub fn tab(app: &mut App) {
    let slash = matches!(active(app), Some(ActiveCompletion::Slash));
    if accept_with(app, true) && slash {
        app.chat_input.input.push(' ');
        app.chat_input.cursor = app.chat_input.input.len();
    }
}

/// True when an `@` token is open: it completes files and plugins.
pub fn active_is_at_mention(app: &App) -> bool {
    matches!(active(app), Some(ActiveCompletion::File { .. }))
}

/// True when the active completion is a slash command's argument-value popup.
pub fn active_is_command_arg(app: &App) -> bool {
    matches!(active(app), Some(ActiveCompletion::CommandArg { .. }))
}

/// The argument-slot popup for `input` with the caret at `caret`: the fixed
/// values of the command's current argument matching the partial token, plus
/// the token's byte range. `None` while the command word phase owns the input
/// (no spec for the head, or the caret still inside the command word).
pub struct CommandArgCompletion {
    pub entries: Vec<CompletionEntry>,
    pub start: usize,
    pub end: usize,
}

pub fn command_arg_completion(
    resources: &InputResources,
    input: &str,
    caret: usize,
) -> Option<CommandArgCompletion> {
    let caret = crate::chat_input::clamp_offset(input, caret);
    let head_end = input.find(char::is_whitespace).unwrap_or(input.len());
    if head_end == input.len() || caret <= head_end || caret > input.len() {
        return None;
    }
    let after = &input[head_end..caret];
    if !after.starts_with(char::is_whitespace) {
        return None;
    }
    let spec = resources.command_spec(&format!("/{}", &input[..head_end]))?;
    let (slot, start, end) = token_slot(after, head_end, caret)?;
    let argument = spec.arguments.get(slot)?;
    let list = argument.values.as_ref()?;
    let partial = input[start..end].to_lowercase();
    let entries = resources
        .value_list(list)
        .iter()
        .filter(|value| value.to_lowercase().starts_with(&partial))
        .map(|value| CompletionEntry {
            label: value.clone(),
            description: argument.description.clone(),
            origin: None,
        })
        .collect();
    Some(CommandArgCompletion {
        entries,
        start,
        end,
    })
}

/// The argument slot the caret is in and the partial token's byte range: one
/// per whitespace-separated token past the command word; a trailing space
/// opens a fresh (empty) token at the caret.
fn token_slot(after: &str, head_end: usize, caret: usize) -> Option<(usize, usize, usize)> {
    let mut tokens: Vec<(usize, usize)> = Vec::new();
    let mut in_token = false;
    for (i, ch) in after.char_indices() {
        let abs = head_end + i;
        if ch.is_whitespace() {
            in_token = false;
        } else if in_token {
            tokens.last_mut().expect("token open").1 = abs + ch.len_utf8();
        } else {
            tokens.push((abs, abs + ch.len_utf8()));
            in_token = true;
        }
    }
    let fresh = after.ends_with(char::is_whitespace);
    let slot = if fresh {
        tokens.len()
    } else {
        tokens.len().checked_sub(1)?
    };
    let (start, end) = if fresh {
        (caret, caret)
    } else {
        *tokens.last()?
    };
    Some((slot, start, end))
}

/// The fixed argument values matching the partial token the caret is in.
fn command_arg_entries(app: &App) -> Vec<CompletionEntry> {
    let input = &app.chat_input.input;
    let caret = crate::chat_input::clamp_offset(input, app.chat_input.cursor);
    command_arg_completion(&app.completion.input_resources, input, caret)
        .map_or_else(Vec::new, |argument| argument.entries)
}

/// True when the active completion is an inline `@file`, `@kind:`, or `/skill`
/// mention, which accepts on Enter without submitting, unlike a slash completion
/// which runs the command. A shell command has no `@file` mentions.
pub fn active_is_mention(app: &App) -> bool {
    match active(app) {
        Some(ActiveCompletion::File { .. }) => app.chat_input.mode != InputMode::Bash,
        Some(ActiveCompletion::Skill { .. } | ActiveCompletion::AtResource { .. }) => true,
        _ => false,
    }
}

fn active(app: &App) -> Option<ActiveCompletion> {
    let input = &app.chat_input.input;
    let caret = crate::chat_input::clamp_offset(input, app.chat_input.cursor);
    // An accepted mention is settled: the caret after it completes nothing.
    if app
        .chat_input
        .mentions
        .spans(input)
        .iter()
        .any(|mention| mention.end == caret)
    {
        return None;
    }
    if let Some((start, end)) = dir_completion::span(app, caret) {
        return Some(ActiveCompletion::Dir { start, end });
    }
    if let Some(start) = skill_entries::mention_start(app) {
        return Some(ActiveCompletion::Skill { start, end: caret });
    }
    if app.chat_input.mode == InputMode::Slash {
        let head_end = input.find(char::is_whitespace).unwrap_or(input.len());
        // Only the command word so far: complete the command itself. Past it
        // and a space, the argument slot completes from the server's specs.
        if head_end == input.len() {
            return Some(ActiveCompletion::Slash);
        }
        return command_arg_completion(&app.completion.input_resources, input, caret).map(
            |argument| ActiveCompletion::CommandArg {
                start: argument.start,
                end: argument.end,
            },
        );
    }
    let start = file_entries::mention_start(&input[..caret])?;
    // A typed `@kind:` prefix completes from the server's lists, not files.
    if let Some(kind) = AtKind::from_token(&input[start..caret]) {
        if file_entries::is_open(at_query(&input[start..caret], kind)) {
            return Some(ActiveCompletion::AtResource {
                kind,
                start,
                end: caret,
            });
        }
    }
    file_entries::is_open(&input[start + 1..caret])
        .then_some(ActiveCompletion::File { start, end: caret })
}

/// The query inside a typed `@`-token: the part after `@session:` and friends.
fn at_query(token: &str, kind: AtKind) -> &str {
    &token[1 + kind.prefix().len()..]
}

/// The `@kind:` items matching the query, best score first; ties keep the server's order.
fn at_resource_entries(app: &App, kind: AtKind, start: usize, end: usize) -> Vec<CompletionEntry> {
    let token = &app.chat_input.input[start..end];
    let query = at_query(token, kind).to_lowercase();
    let mut scored: Vec<(i64, CompletionEntry)> = app
        .completion
        .input_resources
        .items(kind)
        .iter()
        .filter_map(|item| {
            let name = item
                .name
                .strip_prefix(kind.prefix())
                .unwrap_or(&item.name)
                .to_lowercase();
            let score = fuzzy::score(&query, &name)?;
            Some((
                score,
                CompletionEntry {
                    label: format!("@{}", item.name),
                    description: item.description.clone(),
                    origin: None,
                },
            ))
        })
        .collect();
    scored.sort_by_key(|(score, _)| std::cmp::Reverse(*score));
    scored.into_iter().map(|(_, entry)| entry).collect()
}

/// `/help` and `/config` outrank equal matches, on the `fuzzy::score` scale.
fn boost(label: &str) -> i64 {
    match label {
        "/help" => 40,
        "/config" => 20,
        _ => 0,
    }
}

/// Matching commands, best score first; ties keep the alphabetical entry order
/// (a stable sort on the score).
fn slash_entries(app: &App) -> Vec<CompletionEntry> {
    // Complete on the word up to the caret, not the whole word.
    let input = &app.chat_input.input;
    let end = crate::chat_input::clamp_offset(input, app.chat_input.cursor);
    let query = input[..end].to_lowercase();
    let entries = commands::entries(&app.completion.skills, |feature| feature.is_on(app));
    let mut scored: Vec<(i64, CompletionEntry)> = entries
        .into_iter()
        .filter_map(|entry| {
            let score =
                fuzzy::score(&query, &entry.label[1..].to_lowercase())? + boost(&entry.label);
            Some((score, entry))
        })
        .collect();
    scored.sort_by_key(|(score, _)| std::cmp::Reverse(*score));
    scored.into_iter().map(|(_, entry)| entry).collect()
}

#[cfg(test)]
mod tests {
    use super::{at_query, AtKind};

    #[test]
    fn the_query_is_the_token_past_the_kind_prefix() {
        assert_eq!(at_query("@session:ab", AtKind::Session), "ab");
        assert_eq!(at_query("@tool:linear.", AtKind::Tool), "linear.");
        assert_eq!(at_query("@agent:", AtKind::Agent), "");
    }

    #[test]
    fn only_the_four_typed_prefixes_complete_as_resources() {
        assert_eq!(AtKind::from_token("@skill:x"), Some(AtKind::Skill));
        assert_eq!(AtKind::from_token("@src/main.rs"), None);
        assert_eq!(AtKind::from_token("@"), None);
    }
}
