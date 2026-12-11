//! Dispatch view: what is running, queued and blocked in the dispatch queue.
//! The first item in the port's order is running. An item whose id already appears
//! earlier in the queue is blocked. All others are queued.

use crate::{Panel, Tone};
use fleet_command_core::dispatchqueue::{Item, State, Target};

pub const PANEL_ID: &str = "dispatch";

const MAX_LINES: usize = 12;

fn target_name(t: &Target) -> &'static str {
    match t {
        Target::WebApp => "acme/web-app",
        Target::ApiCore => "acme/api-core",
        Target::DataPipe => "acme/data-pipe",
    }
}

fn describe(item: &Item) -> String {
    format!("#{} priority {} for {}", item.cid, item.prio, target_name(&item.target))
}

pub fn panel(q: &fleet_command_core::dispatchqueue::State) -> crate::Panel {
    let state: &State = q;
    let mut p = Panel::new(PANEL_ID, "Dispatch");
    if state.queue.is_empty() {
        p.push(Tone::Calm, "nothing here yet");
        return p;
    }
    let total = state.queue.len();
    let shown = if total > MAX_LINES { MAX_LINES - 1 } else { total };
    let mut idx: usize = 0;
    for item in state.queue.iter().take(shown) {
        let mut duplicate = false;
        for earlier in state.queue.iter().take(idx) {
            if earlier.cid == item.cid {
                duplicate = true;
            }
        }
        if duplicate {
            p.push(Tone::Warn, &format!("blocked: {}", describe(item)));
        } else if idx == 0 {
            p.push(Tone::Calm, &format!("running: {}", describe(item)));
        } else {
            p.push(Tone::Info, &format!("queued: {}", describe(item)));
        }
        idx = idx.saturating_add(1);
    }
    if total > shown {
        let rest = total.saturating_sub(shown);
        p.push(Tone::Info, &format!("+{} more", rest));
    }
    p
}
