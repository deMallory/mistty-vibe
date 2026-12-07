//! The Ctrl+P command palette: a searchable modal over the slash commands and
//! skills the app server serves in `input/resources/read` (MTY-1252). Rows
//! come from the server only, never from the client's dispatch table.

use crossterm::event::{KeyCode, KeyEvent};

use crate::app::App;
use crate::hints::{self, action, key, Hint};
use crate::search_field::{self, Outcome};

/// One palette line: a section rule the cursor skips, or a command/skill row.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Item {
    Header(&'static str),
    Row { label: String, description: String },
}

/// The palette rows: server-served commands, then skills, each section sorted.
pub fn entries(app: &App) -> Vec<Item> {
    let resources = &app.completion.input_resources;
    let mut items = vec![Item::Header("Commands")];
    let mut commands: Vec<(String, String)> = resources
        .commands
        .iter()
        .flat_map(|spec| {
            spec.aliases
                .iter()
                .filter(|alias| alias.starts_with('/'))
                .map(|alias| (alias.clone(), spec.description.clone()))
                .collect::<Vec<_>>()
        })
        .collect();
    commands.sort();
    items.extend(
        commands
            .into_iter()
            .map(|(label, description)| Item::Row { label, description }),
    );
    if !resources.skills.is_empty() {
        items.push(Item::Header("Skills"));
        let mut skills: Vec<(String, String)> = resources
            .skills
            .iter()
            .map(|skill| (format!("/{}", skill.name), skill.description.clone()))
            .collect();
        skills.sort();
        items.extend(
            skills
                .into_iter()
                .map(|(label, description)| Item::Row { label, description }),
        );
    }
    items
}

/// Rows whose label or description contains the query, plus the header above
/// each kept row. A header goes out once, before its first kept row.
pub fn filter(items: &[Item], query: &str) -> Vec<Item> {
    let query = query.to_lowercase();
    let mut out = Vec::new();
    let mut header = None;
    for item in items {
        match item {
            Item::Header(_) => header = Some(item.clone()),
            Item::Row { label, description } => {
                let hit = label.to_lowercase().contains(&query)
                    || description.to_lowercase().contains(&query);
                if hit {
                    out.extend(header.take());
                    out.push(item.clone());
                }
            }
        }
    }
    out
}

/// The filtered items for the palette's current query.
pub fn visible(app: &App) -> Vec<Item> {
    filter(&entries(app), &app.command_palette.search.query)
}

/// The indices the cursor may land on: rows only, never headers.
pub fn row_indices(items: &[Item]) -> Vec<usize> {
    items
        .iter()
        .enumerate()
        .filter(|(_, item)| matches!(item, Item::Row { .. }))
        .map(|(index, _)| index)
        .collect()
}

/// Open the palette with an empty, focused query and the cursor on the first row.
pub fn open(app: &mut App) {
    app.command_palette.open = true;
    app.command_palette.search = search_field::Search {
        focused: true,
        ..search_field::Search::default()
    };
    fix(app);
}

pub fn close(app: &mut App) {
    app.command_palette.open = false;
}

/// Esc clears the query first, then closes.
pub fn escape(app: &mut App) {
    if app.command_palette.search.query.is_empty() {
        close(app);
    } else {
        search_field::clear(&mut app.command_palette.search);
        app.command_palette.search.focused = true;
        fix(app);
    }
}

/// Move the cursor to the next or previous row, skipping headers, clamped.
pub fn navigate(app: &mut App, down: bool) {
    let rows = row_indices(&visible(app));
    let Some(position) = rows
        .iter()
        .position(|index| *index == app.command_palette.selected)
    else {
        return;
    };
    let moved = if down {
        position + 1
    } else {
        position.saturating_sub(1)
    };
    if let Some(&index) = rows.get(moved) {
        app.command_palette.selected = index;
    }
}

/// Put the selected command in the composer to run or extend. A prompt draft
/// it replaces is stashed and comes back after the next submit.
pub fn accept(app: &mut App) -> bool {
    let items = visible(app);
    let Some(Item::Row { label, .. }) = items.get(app.command_palette.selected) else {
        return false;
    };
    let mut text = label.clone();
    text.push(' ');
    close(app);
    crate::composer_stash::park(app);
    // Loads the leading `/` as the mode, so `full_text` does not double it.
    app.chat_input.load_full_text(text);
    crate::completion_manager::input_changed(app);
    true
}

/// Handle one key while the palette owns the screen.
pub fn handle_key(app: &mut App, key: KeyEvent) {
    if key.code == KeyCode::Esc {
        escape(app);
        return;
    }
    match search_field::handle_key(&mut app.command_palette.search, &key) {
        Outcome::Filtered => fix(app),
        Outcome::Consumed => {}
        Outcome::Pass => match key.code {
            KeyCode::Up => navigate(app, false),
            KeyCode::Down => navigate(app, true),
            KeyCode::Enter => {
                accept(app);
            }
            _ => {}
        },
    }
}

/// Type pasted text into the query.
pub fn paste(app: &mut App, text: &str) {
    if search_field::paste(&mut app.command_palette.search, text) {
        fix(app);
    }
}

/// The footer hints, state-following: no select hint while no row shows.
/// Order is moves, then actions, then `esc` last (vibe-tui-controls).
pub fn hints(app: &App) -> Vec<Hint> {
    let mut list = vec![
        hints::NAVIGATE,
        (key::CTRL_P, action::CLOSE),
        hints::SEARCH,
        hints::CANCEL,
    ];
    if !row_indices(&visible(app)).is_empty() {
        list.insert(1, hints::SELECT);
    }
    list
}

/// Land the cursor on the first row of the filtered list.
fn fix(app: &mut App) {
    app.command_palette.selected = visible(app)
        .iter()
        .position(|item| matches!(item, Item::Row { .. }))
        .unwrap_or(0);
}
