use fleet_command_core::decisioncustody::{Exc, Order, State, Tier};
use fleet_command_views::decisions::{panel, PANEL_ID};
use fleet_command_views::Tone;

fn empty_state() -> State {
    State { cos: None, caretaker: None, worker: None, orders: Vec::new() }
}

fn typical_state() -> State {
    State {
        cos: Some(Exc { topic: 7, ver: 0, submitted: false }),
        caretaker: Some(Exc { topic: 3, ver: 1, submitted: true }),
        worker: None,
        orders: vec![Order { tier: Tier::Worker, topic: 2 }],
    }
}

fn big_state() -> State {
    let mut orders: Vec<Order> = Vec::new();
    for i in 0..12 {
        orders.push(Order { tier: Tier::Caretaker, topic: i });
    }
    State {
        cos: Some(Exc { topic: 1, ver: 0, submitted: false }),
        caretaker: Some(Exc { topic: 2, ver: 0, submitted: false }),
        worker: Some(Exc { topic: 3, ver: 0, submitted: false }),
        orders: orders,
    }
}

#[test]
fn empty_state_is_one_calm_line() {
    let p = panel(&empty_state());
    assert_eq!(p.id, PANEL_ID);
    assert_eq!(p.title, "Decisions");
    assert_eq!(p.lines.len(), 1);
    assert_eq!(p.lines[0].tone, Tone::Calm);
    assert_eq!(p.lines[0].text, "nothing here yet");
}

#[test]
fn golden_empty() {
    assert_eq!(panel(&empty_state()).render_text(), "== Decisions ==\n   nothing here yet\n");
}

#[test]
fn golden_typical() {
    assert_eq!(
        panel(&typical_state()).render_text(),
        "== Decisions ==\n!! owner: topic 7 waits on you\n!  caretaker: topic 3 sent up\nok worker: topic 2 will not be raised again\n"
    );
}

#[test]
fn typical_tones() {
    let p = panel(&typical_state());
    let tones: Vec<Tone> = p.lines.iter().map(|l| l.tone).collect();
    assert_eq!(tones, vec![Tone::Alert, Tone::Warn, Tone::Done]);
}

#[test]
fn held_lower_down_is_calm_and_resolved_owner_is_done() {
    let mut s = empty_state();
    s.worker = Some(Exc { topic: 5, ver: 0, submitted: false });
    s.cos = Some(Exc { topic: 4, ver: 1, submitted: true });
    let p = panel(&s);
    assert_eq!(p.lines[0].tone, Tone::Done);
    assert_eq!(p.lines[1].tone, Tone::Calm);
}

#[test]
fn many_items_are_cut_at_twelve_lines() {
    let p = panel(&big_state());
    assert_eq!(p.lines.len(), 12);
    let last = &p.lines[11];
    assert_eq!(last.tone, Tone::Info);
    assert_eq!(last.text, "+4 more");
    let alerts = p.lines.iter().filter(|l| l.tone == Tone::Alert).count();
    assert_eq!(alerts, 1);
}

#[test]
fn exactly_twelve_items_are_not_cut() {
    let mut s = big_state();
    s.orders.truncate(9);
    let p = panel(&s);
    assert_eq!(p.lines.len(), 12);
    assert!(p.lines.iter().all(|l| l.tone != Tone::Info));
}

#[test]
fn same_input_same_text() {
    let a = panel(&typical_state()).render_text();
    let b = panel(&typical_state()).render_text();
    assert_eq!(a, b);
}

#[test]
fn text_is_ascii() {
    assert!(panel(&big_state()).render_text().is_ascii());
}
