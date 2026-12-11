//! Overview: the initiative status, phase and progress bar as a calm panel.
use crate::{Panel, Tone};
use fleet_command_core::initiativelifecycle::Status;
use fleet_command_core::initiativeprogress;

pub const PANEL_ID: &str = "overview";

const MAX_LINES: usize = 12;

fn status_line(s: Status) -> (Tone, &'static str) {
    match s {
        Status::Draft => (Tone::Calm, "initiative is a draft"),
        Status::Discovery => (Tone::Calm, "initiative is in discovery"),
        Status::Ready => (Tone::Calm, "initiative is ready"),
        Status::Active => (Tone::Calm, "initiative is active"),
        Status::Paused => (Tone::Warn, "initiative is paused"),
        Status::Done => (Tone::Done, "initiative is done"),
        Status::Cancelled => (Tone::Alert, "initiative was cancelled"),
    }
}

pub fn panel(
    life: &fleet_command_core::initiativelifecycle::State,
    progress: &fleet_command_core::initiativeprogress::State,
) -> crate::Panel {
    let mut p = Panel::new(PANEL_ID, "Overview");
    let cells = initiativeprogress::bar(progress);
    let total = cells.len();
    let done = cells.iter().filter(|c| **c).count();
    let empty = life.status == Status::Draft
        && life.drafts.is_empty()
        && life.queue.is_empty()
        && life.held.is_empty()
        && life.workers.is_empty()
        && life.ledger.is_empty()
        && done == 0
        && !progress.blocked;
    if empty {
        p.push(Tone::Calm, "nothing here yet");
        return p;
    }
    let mut items: Vec<(Tone, String)> = Vec::new();
    let (tone, text) = status_line(life.status);
    items.push((tone, text.to_string()));
    let mut bar_text = String::new();
    for c in cells.iter() {
        if *c {
            bar_text.push('#');
        } else {
            bar_text.push('-');
        }
    }
    items.push((Tone::Info, format!("{}/{} [{}]", done, total, bar_text)));
    if progress.blocked {
        items.push((Tone::Alert, "blocked: needs a person".to_string()));
    }
    items.push((
        Tone::Calm,
        format!(
            "queued {}, held {}, working {}, finished {}",
            life.queue.len(),
            life.held.len(),
            life.workers.len(),
            life.ledger.len()
        ),
    ));
    for d in life.drafts.iter() {
        let word = if d.approved { "approved" } else { "waiting" };
        items.push((Tone::Calm, format!("draft {}: {}", d.id, word)));
    }
    if items.len() > MAX_LINES {
        let keep = MAX_LINES - 1;
        let more = items.len() - keep;
        items.truncate(keep);
        items.push((Tone::Info, format!("+{} more", more)));
    }
    for (t, s) in items.iter() {
        p.push(*t, s);
    }
    p
}
