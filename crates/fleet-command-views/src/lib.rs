#![forbid(unsafe_code)]
//! Fleet Command views: pure, deterministic view-models that turn core machine states into
//! text panels. No clock, no IO, no randomness. Each view lives in its own module.

pub mod overview;
pub mod board;
pub mod dispatch;
pub mod decisions;
pub mod health;
pub mod thread;

pub const PANEL_IDS: [&str; 6] = [
    board::PANEL_ID,
    overview::PANEL_ID,
    dispatch::PANEL_ID,
    decisions::PANEL_ID,
    health::PANEL_ID,
    thread::PANEL_ID,
];

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Tone {
    Calm,
    Info,
    Warn,
    Alert,
    Done,
}

impl Tone {
    fn marker(&self) -> &'static str {
        match self {
            Tone::Calm => "   ",
            Tone::Info => "i  ",
            Tone::Warn => "!  ",
            Tone::Alert => "!! ",
            Tone::Done => "ok ",
        }
    }
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Line {
    pub tone: Tone,
    pub text: String,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Panel {
    pub id: &'static str,
    pub title: String,
    pub lines: Vec<Line>,
}

impl Panel {
    pub fn new(id: &'static str, title: &str) -> Panel {
        Panel { id: id, title: title.to_string(), lines: Vec::new() }
    }

    pub fn push(&mut self, tone: Tone, text: &str) {
        self.lines.push(Line { tone: tone, text: text.to_string() });
    }

    pub fn render_text(&self) -> String {
        let mut out = format!("== {} ==\n", self.title);
        if self.lines.is_empty() {
            out.push_str("(nothing to show)\n");
            return out;
        }
        for line in self.lines.iter() {
            out.push_str(line.tone.marker());
            out.push_str(&line.text);
            out.push('\n');
        }
        out
    }
}
