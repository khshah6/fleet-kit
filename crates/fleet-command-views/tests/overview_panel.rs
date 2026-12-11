use fleet_command_core::initiativelifecycle::{Draft, State, Status};
use fleet_command_core::initiativeprogress;
use fleet_command_views::overview::{panel, PANEL_ID};
use fleet_command_views::Tone;

fn life(status: Status, drafts: Vec<Draft>) -> State {
    State {
        status: status,
        rev: 0,
        note: 0,
        drafts: drafts,
        queue: vec![],
        held: vec![],
        workers: vec![],
        ledger: vec![],
    }
}

fn prog(filled: i64, blocked: bool) -> initiativeprogress::State {
    initiativeprogress::State { filled: filled, verified: filled, blocked: blocked }
}

fn many(n: i64) -> Vec<Draft> {
    let mut v = Vec::new();
    for i in 0..n {
        v.push(Draft { id: i, approved: false });
    }
    v
}

#[test]
fn empty_state_is_calm() {
    let p = panel(&life(Status::Draft, vec![]), &prog(0, false));
    assert_eq!(p.id, PANEL_ID);
    assert_eq!(p.title, "Overview");
    assert_eq!(p.lines.len(), 1);
    assert_eq!(p.lines[0].tone, Tone::Calm);
    assert_eq!(p.lines[0].text, "nothing here yet");
}

#[test]
fn typical_state() {
    let p = panel(&life(Status::Active, many(2)), &prog(2, false));
    assert_eq!(p.lines[0].text, "initiative is active");
    assert_eq!(p.lines[1].tone, Tone::Info);
    assert_eq!(p.lines[1].text, "2/4 [##--]");
    assert_eq!(p.lines.len(), 5);
}

#[test]
fn boundary_cut_at_twelve_lines() {
    let p = panel(&life(Status::Active, many(20)), &prog(1, false));
    assert_eq!(p.lines.len(), 12);
    let last = &p.lines[11];
    assert_eq!(last.tone, Tone::Info);
    // 3 fixed lines + 20 drafts = 23 items, 11 kept, 12 cut
    assert_eq!(last.text, "+12 more");
}

#[test]
fn exactly_twelve_is_not_cut() {
    let p = panel(&life(Status::Active, many(9)), &prog(1, false));
    assert_eq!(p.lines.len(), 12);
    assert!(!p.lines[11].text.contains("more"));
}

#[test]
fn deterministic() {
    let a = panel(&life(Status::Paused, many(3)), &prog(3, true));
    let b = panel(&life(Status::Paused, many(3)), &prog(3, true));
    assert_eq!(a.render_text(), b.render_text());
}

#[test]
fn odd_progress_does_not_panic() {
    let p = panel(&life(Status::Done, vec![]), &prog(-5, false));
    assert_eq!(p.lines[1].text, "0/4 [----]");
    let q = panel(&life(Status::Done, vec![]), &prog(i64::MAX, false));
    assert_eq!(q.lines[1].text, "4/4 [####]");
    assert_eq!(q.lines[0].tone, Tone::Done);
}

#[test]
fn golden_typical() {
    let mut l = life(Status::Active, vec![Draft { id: 1, approved: true }]);
    l.queue = vec![5, 6];
    l.workers = vec![7];
    l.ledger = vec![8];
    let p = panel(&l, &prog(2, false));
    let want = "== Overview ==\n   initiative is active\ni  2/4 [##--]\n   queued 2, held 0, working 1, finished 1\n   draft 1: approved\n";
    assert_eq!(p.render_text(), want);
}

#[test]
fn golden_cancelled_blocked() {
    let p = panel(&life(Status::Cancelled, vec![]), &prog(1, true));
    let want = "== Overview ==\n!! initiative was cancelled\ni  1/4 [#---]\n!! blocked: needs a person\n   queued 0, held 0, working 0, finished 0\n";
    assert_eq!(p.render_text(), want);
}
