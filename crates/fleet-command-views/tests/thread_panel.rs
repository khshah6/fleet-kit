use fleet_command_core::completedledger::{Entry, Repo, State as Ledger};
use fleet_command_core::scopedcosthread::{Draft, State as Thread};
use fleet_command_views::thread::{panel, PANEL_ID};
use fleet_command_views::Tone;

fn no_thread() -> Thread {
    Thread { drafts: vec![] }
}

fn no_ledger() -> Ledger {
    Ledger { ledger: vec![], live: vec![] }
}

fn entry(id: i64, repo: Repo, tick: i64) -> Entry {
    Entry { id: id, repo: repo, tick: tick }
}

#[test]
fn empty_state_is_one_calm_line() {
    let p = panel(&no_thread(), &no_ledger());
    assert_eq!(p.id, PANEL_ID);
    assert_eq!(p.title, "Thread");
    assert_eq!(p.lines.len(), 1);
    assert_eq!(p.lines[0].tone, Tone::Calm);
    assert_eq!(p.lines[0].text, "nothing here yet");
}

#[test]
fn golden_empty() {
    let p = panel(&no_thread(), &no_ledger());
    assert_eq!(p.render_text(), "== Thread ==\n   nothing here yet\n");
}

#[test]
fn golden_typical() {
    let t = Thread {
        drafts: vec![
            Draft { id: 1, entity: 7, rev: 2, launched: false },
            Draft { id: 2, entity: 8, rev: 1, launched: true },
        ],
    };
    let l = Ledger {
        ledger: vec![entry(5, Repo::WebApp, 10), entry(6, Repo::ApiCore, 20)],
        live: vec![],
    };
    let expected = "== Thread ==\n\
i  draft 1 in progress (item 7, edit 2)\n\
\x20\x20\x20draft 2 sent (item 8)\n\
ok acme/api-core finished item 6\n\
ok acme/web-app finished item 5\n";
    assert_eq!(panel(&t, &l).render_text(), expected);
}

#[test]
fn typical_tones() {
    let t = Thread { drafts: vec![Draft { id: 1, entity: 7, rev: 2, launched: false }] };
    let l = Ledger { ledger: vec![entry(5, Repo::DataPipe, 10)], live: vec![] };
    let p = panel(&t, &l);
    assert_eq!(p.lines.len(), 2);
    assert_eq!(p.lines[0].tone, Tone::Info);
    assert_eq!(p.lines[1].tone, Tone::Done);
}

#[test]
fn many_items_are_cut_at_twelve_lines() {
    let mut es: Vec<Entry> = Vec::new();
    for i in 0..15 {
        es.push(entry(i, Repo::WebApp, i));
    }
    let l = Ledger { ledger: es, live: vec![] };
    let p = panel(&no_thread(), &l);
    assert_eq!(p.lines.len(), 12);
    assert_eq!(p.lines[11].tone, Tone::Info);
    assert_eq!(p.lines[11].text, "+4 more");
    assert_eq!(p.lines[0].text, "acme/web-app finished item 14");
}

#[test]
fn exactly_twelve_items_are_not_cut() {
    let mut es: Vec<Entry> = Vec::new();
    for i in 0..12 {
        es.push(entry(i, Repo::ApiCore, i));
    }
    let l = Ledger { ledger: es, live: vec![] };
    let p = panel(&no_thread(), &l);
    assert_eq!(p.lines.len(), 12);
    assert_eq!(p.lines[11].tone, Tone::Done);
}

#[test]
fn same_input_same_text() {
    let t = Thread { drafts: vec![Draft { id: 3, entity: 1, rev: 0, launched: false }] };
    let l = Ledger { ledger: vec![entry(1, Repo::WebApp, 5), entry(2, Repo::DataPipe, 5)], live: vec![1] };
    assert_eq!(panel(&t, &l).render_text(), panel(&t, &l).render_text());
}

#[test]
fn extreme_numbers_do_not_panic() {
    let t = Thread { drafts: vec![Draft { id: i64::MIN, entity: i64::MAX, rev: -1, launched: false }] };
    let l = Ledger { ledger: vec![entry(i64::MAX, Repo::WebApp, i64::MIN)], live: vec![] };
    let p = panel(&t, &l);
    assert_eq!(p.lines.len(), 2);
}
