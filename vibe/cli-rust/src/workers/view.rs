//! The host's screen in a terminal: one worker's last lines at a time, picked by key.

use std::io::{stdout, Stdout};

use anyhow::Result;
use crossterm::event::{Event, KeyCode, KeyEvent, KeyEventKind, KeyModifiers};
use crossterm::{cursor, execute, terminal};
use ratatui::backend::CrosstermBackend;
use ratatui::layout::{Constraint, Layout};
use ratatui::style::{Modifier, Style};
use ratatui::text::{Line, Span};
use ratatui::widgets::{Paragraph, Wrap};
use ratatui::{Frame, Terminal};
use tokio::sync::mpsc;

use super::tail::{Tail, WorkerEvent};
use crate::server::signal::ShutdownSignal;

pub struct Worker {
    pub title: String,
    pub session_id: String,
}

#[derive(Debug, PartialEq)]
pub enum Key {
    Stop,
    Select(usize),
}

/// Show the workers until Ctrl+C, a stop signal or the app-server ending; the exit code.
pub async fn run(
    workers: &[Worker],
    shutdown: &mut ShutdownSignal,
    mut events: mpsc::UnboundedReceiver<(usize, WorkerEvent)>,
) -> u8 {
    let mut screen = match Screen::open() {
        Ok(screen) => screen,
        Err(error) => return super::fail(&error),
    };
    let (keys_tx, mut keys) = mpsc::unbounded_channel();
    // Blocks on the terminal for the process's life; a blocking task would hold the runtime's shutdown.
    std::thread::spawn(move || {
        while let Ok(event) = crate::terminal_read::read() {
            if keys_tx.send(event).is_err() {
                break;
            }
        }
    });
    let mut tails: Vec<Tail> = workers.iter().map(|_| Tail::default()).collect();
    let mut selected = 0;
    let ended = loop {
        if let Err(error) = screen.draw(workers, &tails, selected) {
            drop(screen);
            return super::fail(&error.into());
        }
        tokio::select! {
            _ = shutdown.wait() => break false,
            Some(event) = keys.recv() => {
                let key = match event {
                    Event::Key(key) => pick(key, selected, workers.len()),
                    _ => None,
                };
                match key {
                    Some(Key::Stop) => break false,
                    Some(Key::Select(index)) => selected = index,
                    None => {}
                }
            }
            event = events.recv() => match event {
                Some((index, event)) => tails[index - 1].apply(event),
                None => break true,
            },
        }
    };
    drop(screen);
    if ended {
        return super::fail(&anyhow::anyhow!("the app-server ended"));
    }
    0
}

/// What a key press does: digits pick a worker, Tab and the arrows cycle, Ctrl+C stops.
pub fn pick(key: KeyEvent, selected: usize, count: usize) -> Option<Key> {
    if key.kind != KeyEventKind::Press || count == 0 {
        return None;
    }
    match key.code {
        KeyCode::Char('c') if key.modifiers.contains(KeyModifiers::CONTROL) => Some(Key::Stop),
        KeyCode::Char(digit @ '1'..='9') => {
            let index = digit as usize - '1' as usize;
            (index < count).then_some(Key::Select(index))
        }
        KeyCode::Tab | KeyCode::Right => Some(Key::Select((selected + 1) % count)),
        KeyCode::BackTab | KeyCode::Left => Some(Key::Select((selected + count - 1) % count)),
        _ => None,
    }
}

/// One row of worker names, the selected one's last lines, then its session id and the keys.
pub fn render(frame: &mut Frame, workers: &[Worker], tails: &[Tail], selected: usize) {
    let [header, body, footer] = Layout::vertical([
        Constraint::Length(1),
        Constraint::Fill(1),
        Constraint::Length(1),
    ])
    .areas(frame.area());
    let names: Vec<Span> = workers
        .iter()
        .zip(tails)
        .enumerate()
        .flat_map(|(index, (worker, tail))| {
            let mark = if tail.busy { "●" } else { "○" };
            let style = if index == selected {
                Style::new().add_modifier(Modifier::REVERSED)
            } else {
                Style::new()
            };
            [
                Span::styled(format!(" {mark} {} ", worker.title), style),
                Span::raw(" "),
            ]
        })
        .collect();
    frame.render_widget(Paragraph::new(Line::from(names)), header);
    let lines: Vec<Line> = tails[selected].lines().map(Line::raw).collect();
    let tail = Paragraph::new(lines).wrap(Wrap { trim: false });
    let hidden = tail
        .line_count(body.width)
        .saturating_sub(body.height.into());
    frame.render_widget(
        tail.scroll((u16::try_from(hidden).unwrap_or(u16::MAX), 0)),
        body,
    );
    let keys = format!(
        "{}  ·  1-9 or Tab: switch  ·  Ctrl+C: stop the workers",
        workers[selected].session_id
    );
    let dim = Style::new().add_modifier(Modifier::DIM);
    frame.render_widget(Paragraph::new(keys).style(dim), footer);
}

struct Screen {
    terminal: Terminal<CrosstermBackend<Stdout>>,
}

impl Screen {
    fn open() -> Result<Self> {
        let terminal = Terminal::new(CrosstermBackend::new(stdout()))?;
        terminal::enable_raw_mode()?;
        let screen = Self { terminal };
        execute!(stdout(), terminal::EnterAlternateScreen, cursor::Hide)?;
        Ok(screen)
    }

    fn draw(&mut self, workers: &[Worker], tails: &[Tail], selected: usize) -> std::io::Result<()> {
        self.terminal
            .draw(|frame| render(frame, workers, tails, selected))
            .map(|_| ())
    }
}

impl Drop for Screen {
    fn drop(&mut self) {
        let _ = execute!(stdout(), cursor::Show, terminal::LeaveAlternateScreen);
        let _ = terminal::disable_raw_mode();
    }
}
