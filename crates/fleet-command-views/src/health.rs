//! Health view: worker liveness, worst first. Pure and deterministic.
use fleet_command_core::fleetliveness::{rank, verdict_of, Sev, State};

use crate::{Panel, Tone};

pub const PANEL_ID: &str = "health";

const MAX_LINES: usize = 12;

pub fn panel(l: &fleet_command_core::fleetliveness::State) -> crate::Panel {
    build(l)
}

fn build(l: &State) -> Panel {
    let mut p = Panel::new(PANEL_ID, "Health");
    if l.rows.is_empty() {
        p.push(Tone::Calm, "nothing here yet");
        return p;
    }
    let mut items: Vec<(u32, i64, Sev)> = Vec::new();
    let mut dead: usize = 0;
    let mut silent: usize = 0;
    let mut healthy: usize = 0;
    for r in l.rows.iter() {
        let s = verdict_of(r);
        match s {
            Sev::Dead => dead = dead.saturating_add(1),
            Sev::Silent => silent = silent.saturating_add(1),
            Sev::Ok => healthy = healthy.saturating_add(1),
        }
        items.push((rank(s), r.id, s));
    }
    // worst first; ties by id so the order is stable
    items.sort_by(|a, b| b.0.cmp(&a.0).then(a.1.cmp(&b.1)));
    let total = items.len();
    let noun = if total == 1 { "worker" } else { "workers" };
    let summary = format!(
        "{} {}: {} dead, {} quiet, {} healthy",
        total, noun, dead, silent, healthy
    );
    let mut lines: Vec<(Tone, String)> = Vec::new();
    lines.push((Tone::Info, summary));
    for item in items.iter() {
        match item.2 {
            Sev::Dead => lines.push((Tone::Alert, format!("worker {} is not responding", item.1))),
            Sev::Silent => lines.push((Tone::Warn, format!("worker {} has gone quiet", item.1))),
            Sev::Ok => {}
        }
    }
    if dead == 0 && silent == 0 {
        lines.push((Tone::Calm, "all fine".to_string()));
    }
    // same cut as the other panels: keep MAX_LINES - 1, then "+N more"
    let count = lines.len();
    let keep = if count > MAX_LINES { MAX_LINES.saturating_sub(1) } else { count };
    for line in lines.iter().take(keep) {
        p.push(line.0, &line.1);
    }
    if count > keep {
        let more = format!("+{} more", count.saturating_sub(keep));
        p.push(Tone::Info, &more);
    }
    p
}
