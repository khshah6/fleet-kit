use fleet_command_core::dispatchqueue::{Item, State, Target};
use fleet_command_views::dispatch::{panel, PANEL_ID};
use fleet_command_views::Tone;

fn item(cid: i64, prio: i64, target: Target) -> Item {
    Item { cid: cid, prio: prio, target: target }
}

fn state(items: Vec<Item>) -> State {
    State { queue: items, seen: Vec::new() }
}

#[test]
fn empty_state_is_one_calm_line() {
    let p = panel(&state(Vec::new()));
    assert_eq!(p.id, PANEL_ID);
    assert_eq!(p.title, "Dispatch");
    assert_eq!(p.lines.len(), 1);
    assert_eq!(p.lines[0].tone, Tone::Calm);
    assert_eq!(p.lines[0].text, "nothing here yet");
}

#[test]
fn typical_state_has_running_then_queued() {
    let p = panel(&state(vec![item(1, 5, Target::WebApp), item(2, 3, Target::ApiCore)]));
    assert_eq!(p.lines.len(), 2);
    assert_eq!(p.lines[0].tone, Tone::Calm);
    assert_eq!(p.lines[1].tone, Tone::Info);
}

#[test]
fn duplicate_id_is_blocked_warn() {
    let p = panel(&state(vec![item(1, 5, Target::WebApp), item(1, 2, Target::DataPipe)]));
    assert_eq!(p.lines[1].tone, Tone::Warn);
}

#[test]
fn thirteen_items_are_cut_at_twelve_lines() {
    let mut items = Vec::new();
    for n in 0..13 {
        items.push(item(n, 100 - n, Target::WebApp));
    }
    let p = panel(&state(items));
    assert_eq!(p.lines.len(), 12);
    assert_eq!(p.lines[11].tone, Tone::Info);
    assert_eq!(p.lines[11].text, "+2 more");
}

#[test]
fn exactly_twelve_items_are_not_cut() {
    let mut items = Vec::new();
    for n in 0..12 {
        items.push(item(n, 100 - n, Target::WebApp));
    }
    let p = panel(&state(items));
    assert_eq!(p.lines.len(), 12);
    assert_eq!(p.lines[11].text, "queued: #11 priority 89 for acme/web-app");
}

#[test]
fn same_input_twice_renders_the_same() {
    let s = state(vec![item(1, 5, Target::WebApp), item(2, 3, Target::ApiCore)]);
    assert_eq!(panel(&s).render_text(), panel(&s).render_text());
}

#[test]
fn golden_empty() {
    let p = panel(&state(Vec::new()));
    assert_eq!(p.render_text(), "== Dispatch ==\n   nothing here yet\n");
}

#[test]
fn golden_typical() {
    let s = state(vec![
        item(1, 5, Target::WebApp),
        item(2, 3, Target::ApiCore),
        item(2, 1, Target::DataPipe),
    ]);
    let want = "== Dispatch ==\n   running: #1 priority 5 for acme/web-app\ni  queued: #2 priority 3 for acme/api-core\n!  blocked: #2 priority 1 for acme/data-pipe\n";
    assert_eq!(panel(&s).render_text(), want);
}
