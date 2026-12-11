//! The Thread view: drafts in progress and the newest completed work. Pure and deterministic.
use crate::{Line, Panel, Tone};
use fleet_command_core::completedledger::Repo;

pub const PANEL_ID: &str = "thread";

const MAX_LINES: usize = 12;

fn repo_name(r: Repo) -> &'static str {
    match r {
        Repo::WebApp => "acme/web-app",
        Repo::ApiCore => "acme/api-core",
        Repo::DataPipe => "acme/data-pipe",
    }
}

pub fn panel(t: &fleet_command_core::scopedcosthread::State, ledger: &fleet_command_core::completedledger::State) -> crate::Panel {
    let mut all: Vec<Line> = Vec::new();
    for d in t.drafts.iter() {
        if d.launched {
            all.push(Line { tone: Tone::Calm, text: format!("draft {} sent (item {})", d.id, d.entity) });
        } else {
            all.push(Line {
                tone: Tone::Info,
                text: format!("draft {} in progress (item {}, edit {})", d.id, d.entity, d.rev),
            });
        }
    }
    let mut entries = ledger.ledger.clone();
    entries.sort_by(|a, b| b.tick.cmp(&a.tick).then(b.id.cmp(&a.id)));
    for e in entries.iter() {
        all.push(Line { tone: Tone::Done, text: format!("{} finished item {}", repo_name(e.repo), e.id) });
    }

    let mut p = Panel::new(PANEL_ID, "Thread");
    if all.is_empty() {
        p.push(Tone::Calm, "nothing here yet");
        return p;
    }
    let total = all.len();
    if total <= MAX_LINES {
        p.lines = all;
        return p;
    }
    let keep = MAX_LINES.saturating_sub(1);
    let hidden = total.saturating_sub(keep);
    all.truncate(keep);
    p.lines = all;
    p.push(Tone::Info, &format!("+{} more", hidden));
    p
}
