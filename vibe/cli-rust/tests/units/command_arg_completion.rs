//! Slash-command argument completion: the server-served value lists offered
//! past a command word and a space (MTY-1245).

use vibe_rs::app::App;
use vibe_rs::completion_manager as completion;
use vibe_rs::input_modes::InputMode;
use vibe_rs::input_resources::{InputCommandSpec, InputResources};

fn resources() -> InputResources {
    let raw = serde_json::json!({
        "sessions": [],
        "commands": [
            {
                "aliases": ["/mcp", "/connectors"],
                "arguments": [
                    {"name": "subcommand", "values": "mcpSubcommands", "description": "add <url>, status, login <alias>, logout <alias>"}
                ]
            },
            {
                "aliases": ["/raw"],
                "arguments": [{"name": "mode", "values": "rawModes", "description": "on or off"}]
            },
            {
                "aliases": ["/goal"],
                "arguments": [{"name": "action", "values": "goalActions", "description": "edit, pause, resume, clear"}]
            }
        ],
        "valueLists": {
            "mcpSubcommands": ["add", "status", "login", "logout"],
            "rawModes": ["on", "off"],
            "goalActions": ["edit", "pause", "resume", "clear"]
        }
    });
    serde_json::from_value(raw).expect("valid InputResources")
}

/// An older app server's response: no commands, no valueLists.
fn legacy_resources() -> InputResources {
    let raw = serde_json::json!({"sessions": [], "agents": [], "skills": [], "tools": []});
    serde_json::from_value(raw).expect("defaults fill the new fields")
}

fn type_slash(app: &mut App, text: &str) -> Vec<String> {
    app.chat_input.mode = InputMode::Slash;
    app.chat_input.input = text.into();
    app.chat_input.cursor = text.len();
    completion::input_changed(app);
    app.completion
        .entries
        .iter()
        .map(|entry| entry.label.clone())
        .collect()
}

#[test]
fn the_new_fields_parse_and_default_when_absent() {
    let full = resources();
    assert_eq!(full.commands.len(), 3);
    assert_eq!(
        full.command_spec("/connectors")
            .map(|spec| spec.aliases.len()),
        Some(2)
    );
    assert_eq!(
        full.value_list("rawModes"),
        &["on".to_owned(), "off".to_owned()]
    );
    let legacy = legacy_resources();
    assert!(legacy.commands.is_empty());
    assert!(legacy.value_lists.is_empty());
    assert_eq!(legacy.command_spec("/mcp"), None);
}

#[test]
fn past_a_command_word_and_space_the_values_are_offered() {
    let mut app = App::default();
    app.completion.input_resources = resources();
    assert_eq!(
        type_slash(&mut app, "mcp "),
        ["add", "status", "login", "logout"]
    );
    assert_eq!(type_slash(&mut app, "raw "), ["on", "off"]);
    assert_eq!(
        type_slash(&mut app, "goal "),
        ["edit", "pause", "resume", "clear"]
    );
    // An alias resolves to the same spec.
    assert_eq!(
        type_slash(&mut app, "connectors "),
        ["add", "status", "login", "logout"]
    );
}

#[test]
fn the_partial_token_filters_the_list() {
    let mut app = App::default();
    app.completion.input_resources = resources();
    assert_eq!(type_slash(&mut app, "mcp lo"), ["login", "logout"]);
    assert_eq!(type_slash(&mut app, "raw o"), ["on", "off"]);
    assert_eq!(type_slash(&mut app, "raw x"), Vec::<String>::new());
}

#[test]
fn the_command_word_phase_and_unknown_commands_stay_closed() {
    let mut app = App::default();
    app.completion.input_resources = resources();
    // Still on the command word: slash completion, not the argument list.
    let labels = type_slash(&mut app, "mc");
    assert!(labels.contains(&"/mcp".to_owned()), "{labels:?}");
    assert!(!labels.contains(&"add".to_owned()), "{labels:?}");
    // A command with no spec: no argument popup.
    assert!(!type_slash(&mut app, "help ").contains(&"add".to_owned()));
    // Past the single fixed-set slot: no popup.
    assert!(type_slash(&mut app, "raw on ").is_empty());
    // An older server's read: nothing served, no popup.
    app.completion.input_resources = legacy_resources();
    assert!(type_slash(&mut app, "mcp ").is_empty());
}

#[test]
fn tab_accepts_the_highlighted_value_into_the_token() {
    let mut app = App::default();
    app.completion.input_resources = resources();
    type_slash(&mut app, "raw o");
    assert!(completion::accept(&mut app));
    assert_eq!(app.chat_input.input, "raw on");
    assert_eq!(app.chat_input.cursor, "raw on".len());
}

#[test]
fn enter_keeps_the_typed_text_as_a_suggestion_only() {
    let mut app = App::default();
    app.completion.input_resources = resources();
    // The popup is open on "edit"; a free-text objective still submits as typed.
    let labels = type_slash(&mut app, "goal e");
    assert_eq!(labels, ["edit"]);
    assert!(!completion::accept_on_enter(&mut app));
    assert_eq!(app.chat_input.input, "goal e");
}

#[test]
fn the_argument_popup_is_reported_for_the_key_hints() {
    let mut app = App::default();
    app.completion.input_resources = resources();
    assert!(!completion::active_is_command_arg(&app));
    type_slash(&mut app, "mcp ");
    assert!(completion::active_is_command_arg(&app));
    type_slash(&mut app, "mc");
    assert!(!completion::active_is_command_arg(&app));
}

#[test]
fn the_wire_names_parse_into_the_spec_types() {
    // The client only reads these types, so build the wire JSON by hand.
    let value = serde_json::json!({
        "aliases": ["/mcp", "/connectors"],
        "arguments": [
            {"name": "subcommand", "values": "mcpSubcommands", "description": "subcommands"}
        ]
    });
    let spec: InputCommandSpec = serde_json::from_value(value).expect("deserialize");
    assert_eq!(spec.aliases, ["/mcp", "/connectors"]);
    assert_eq!(spec.arguments.len(), 1);
    assert_eq!(spec.arguments[0].name, "subcommand");
    assert_eq!(spec.arguments[0].values.as_deref(), Some("mcpSubcommands"));
    // Missing fields default, so an older server's entry still parses.
    let bare: InputCommandSpec = serde_json::from_value(serde_json::json!({})).expect("defaults");
    assert!(bare.aliases.is_empty());
    assert!(bare.arguments.is_empty());
}
