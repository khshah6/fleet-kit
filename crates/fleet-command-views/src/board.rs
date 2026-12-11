//! Board: the initiative cards as a calm panel, cards that need a person first.
use crate::{Panel, Tone};
use fleet_command_core::canonicalviewmodel::{blocked_count, card, Attention, Card, State};

pub const PANEL_ID: &str = "board";

const MAX_LINES: usize = 12;

// Group of a calm card: 0 running, 1 queued, 2 done.
fn group(c: &Card) -> usize {
    if c.workers == 0 {
        1
    } else if c.done >= c.workers {
        2
    } else {
        0
    }
}

fn group_name(g: usize) -> &'static str {
    match g {
        0 => "running",
        1 => "queued",
        _ => "done",
    }
}

pub fn panel(s: &State) -> crate::Panel {
    let mut p = Panel::new(PANEL_ID, "Board");
    let inits = &s.model.initiatives;
    if inits.is_empty() {
        p.push(Tone::Calm, "nothing here yet");
        return p;
    }
    let mut workers: usize = 0;
    let mut blocked: i64 = 0;
    for x in inits.iter() {
        workers = workers.saturating_add(x.workers.len());
        blocked = blocked.saturating_add(blocked_count(&x.workers));
    }
    let mut items: Vec<(Tone, String)> = Vec::new();
    items.push((
        Tone::Info,
        format!("initiatives: {}, workers: {}, blocked: {}", inits.len(), workers, blocked),
    ));
    let cards: Vec<Card> = inits.iter().map(card).collect();
    for c in cards.iter() {
        if c.attention == Attention::NeedsYou {
            let tone = if c.blocked >= c.workers { Tone::Alert } else { Tone::Warn };
            items.push((
                tone,
                format!("initiative {}: {} of {} workers blocked", c.iid, c.blocked, c.workers),
            ));
        }
    }
    for g in 0..3usize {
        for c in cards.iter() {
            if c.attention == Attention::Calm && group(c) == g {
                let text = if c.workers == 0 {
                    format!("{} initiative {}: no workers yet", group_name(g), c.iid)
                } else {
                    format!("{} initiative {}: {}/{} done", group_name(g), c.iid, c.done, c.workers)
                };
                items.push((Tone::Calm, text));
            }
        }
    }
    if items.len() > MAX_LINES {
        let keep = MAX_LINES - 1;
        let more = items.len() - keep;
        items.truncate(keep);
        items.push((Tone::Info, format!("+{} more", more)));
    }
    for (t, text) in items.iter() {
        p.push(*t, text);
    }
    p
}
