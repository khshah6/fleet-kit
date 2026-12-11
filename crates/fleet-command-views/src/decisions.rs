//! Decisions view: which tier holds which exception, and what waits on the owner.
use crate::{Panel, Tone};
use fleet_command_core::decisioncustody::{get_slot, State, Tier};

pub const PANEL_ID: &str = "decisions";

const MAX_LINES: usize = 12;

fn tier_name(t: Tier) -> &'static str {
    match t {
        Tier::Cos => "owner",
        Tier::Caretaker => "caretaker",
        Tier::Worker => "worker",
    }
}

fn slot_line(d: &State, t: Tier) -> Option<(Tone, String)> {
    let x = match get_slot(d, t) {
        Some(x) => x,
        None => return None,
    };
    let name = tier_name(t);
    let line = match (t, x.submitted) {
        (Tier::Cos, false) => (Tone::Alert, format!("{}: topic {} waits on you", name, x.topic)),
        (Tier::Cos, true) => (Tone::Done, format!("{}: topic {} resolved", name, x.topic)),
        (_, true) => (Tone::Warn, format!("{}: topic {} sent up", name, x.topic)),
        (_, false) => (Tone::Calm, format!("{}: topic {} held here", name, x.topic)),
    };
    Some(line)
}

pub fn panel(d: &fleet_command_core::decisioncustody::State) -> Panel {
    let mut all: Vec<(Tone, String)> = Vec::new();
    // Closest to the owner first.
    let tiers = [Tier::Cos, Tier::Caretaker, Tier::Worker];
    for t in tiers.iter() {
        if let Some(l) = slot_line(d, *t) {
            all.push(l);
        }
    }
    for o in d.orders.iter() {
        all.push((
            Tone::Done,
            format!("{}: topic {} will not be raised again", tier_name(o.tier), o.topic),
        ));
    }
    let mut p = Panel::new(PANEL_ID, "Decisions");
    if all.is_empty() {
        p.push(Tone::Calm, "nothing here yet");
        return p;
    }
    let total = all.len();
    if total <= MAX_LINES {
        for (tone, text) in all.iter() {
            p.push(*tone, text);
        }
    } else {
        let keep = MAX_LINES.saturating_sub(1);
        for (tone, text) in all.iter().take(keep) {
            p.push(*tone, text);
        }
        let more = total.saturating_sub(keep);
        p.push(Tone::Info, &format!("+{} more", more));
    }
    p
}
