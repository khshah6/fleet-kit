use fleet_command_core::fleetliveness::{mk_state, Act, Beat, Row, State};
use fleet_command_views::health::{panel, PANEL_ID};
use fleet_command_views::Tone;

fn row(id: i64, beat: Beat, act: Act, owner: bool) -> Row {
    Row { id: id, beat: beat, act: act, owner: owner }
}

fn many(n: i64) -> State {
    let mut rows: Vec<Row> = Vec::new();
    for i in 0..n {
        rows.push(row(i, Beat::Gone, Act::Idle, false));
    }
    mk_state(rows)
}

#[test]
fn empty_state_is_calm() {
    let p = panel(&mk_state(Vec::new()));
    assert_eq!(p.id, PANEL_ID);
    assert_eq!(p.title, "Health");
    assert_eq!(p.lines.len(), 1);
    assert_eq!(p.lines[0].tone, Tone::Calm);
    assert_eq!(p.render_text(), "== Health ==\n   nothing here yet\n");
}

#[test]
fn golden_typical_state() {
    let s = mk_state(vec![
        row(1, Beat::Fresh, Act::Idle, false),
        row(2, Beat::Gone, Act::Idle, false),
        row(3, Beat::Stale, Act::Busy, false),
    ]);
    assert_eq!(
        panel(&s).render_text(),
        "== Health ==\ni  3 workers: 1 dead, 1 quiet, 1 healthy\n!! worker 2 is not responding\n!  worker 3 has gone quiet\n"
    );
}

#[test]
fn golden_single_healthy() {
    let s = mk_state(vec![row(5, Beat::Fresh, Act::Busy, true)]);
    assert_eq!(
        panel(&s).render_text(),
        "== Health ==\ni  1 worker: 0 dead, 0 quiet, 1 healthy\n   all fine\n"
    );
}

#[test]
fn cut_at_twelve_lines() {
    let p = panel(&many(13));
    assert_eq!(p.lines.len(), 12);
    assert_eq!(p.lines[11].tone, Tone::Info);
    assert_eq!(p.lines[11].text, "+3 more");
}

#[test]
fn healthy_workers_collapse_to_one_line() {
    let p = panel(&mk_state(vec![
        row(1, Beat::Fresh, Act::Idle, false),
        row(2, Beat::Fresh, Act::Idle, false),
    ]));
    assert_eq!(p.lines.len(), 2);
    assert_eq!(p.lines[1].text, "all fine");
}

#[test]
fn eleven_rows_are_not_cut() {
    let p = panel(&many(11));
    assert_eq!(p.lines.len(), 12);
    assert_eq!(p.lines[11].text, "worker 10 is not responding");
}

#[test]
fn worst_first_in_big_state() {
    let mut rows: Vec<Row> = Vec::new();
    for i in 0..12 {
        rows.push(row(i, Beat::Fresh, Act::Idle, false));
    }
    rows.push(row(99, Beat::Gone, Act::Idle, false));
    let p = panel(&mk_state(rows));
    assert_eq!(p.lines.len(), 2);
    assert_eq!(p.lines[1].tone, Tone::Alert);
    assert_eq!(p.lines[1].text, "worker 99 is not responding");
}

#[test]
fn deterministic() {
    let s = many(7);
    assert_eq!(panel(&s).render_text(), panel(&s).render_text());
}
