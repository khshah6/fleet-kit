use fleet_command_core::canonicalviewmodel::{Initiative, Model, Repo, Stage, State, Ui, View, Worker};
use fleet_command_views::board::{panel, PANEL_ID};
use fleet_command_views::Tone;

fn w(wid: i64, stage: Stage) -> Worker {
    Worker { wid: wid, stage: stage, repo: Repo::WebApp }
}

fn init(iid: i64, workers: Vec<Worker>) -> Initiative {
    Initiative { iid: iid, cid: 100 + iid, workers: workers }
}

fn state(initiatives: Vec<Initiative>) -> State {
    State {
        model: Model { initiatives: initiatives },
        ui: Ui { view: View::Home, focus: None },
    }
}

fn typical() -> State {
    state(vec![
        init(1, vec![w(1, Stage::Running), w(2, Stage::Done)]),
        init(2, vec![w(3, Stage::Blocked), w(4, Stage::Running)]),
        init(3, vec![w(5, Stage::Blocked)]),
        init(4, vec![]),
        init(5, vec![w(6, Stage::Done)]),
    ])
}

#[test]
fn empty_state_is_calm() {
    let p = panel(&state(vec![]));
    assert_eq!(p.id, PANEL_ID);
    assert_eq!(p.title, "Board");
    assert_eq!(p.lines.len(), 1);
    assert_eq!(p.lines[0].tone, Tone::Calm);
    assert_eq!(p.lines[0].text, "nothing here yet");
}

#[test]
fn typical_puts_attention_first() {
    let p = panel(&typical());
    assert_eq!(p.lines.len(), 6);
    assert_eq!(p.lines[0].tone, Tone::Info);
    assert_eq!(p.lines[1].tone, Tone::Warn);
    assert_eq!(p.lines[2].tone, Tone::Alert);
    assert_eq!(p.lines[3].tone, Tone::Calm);
}

#[test]
fn many_cards_cut_to_exactly_twelve() {
    let mut v = Vec::new();
    for i in 0..20 {
        v.push(init(i, vec![w(i, Stage::Running)]));
    }
    let p = panel(&state(v));
    assert_eq!(p.lines.len(), 12);
    assert_eq!(p.lines[11].tone, Tone::Info);
    assert_eq!(p.lines[11].text, "+10 more");
}

#[test]
fn thirteen_lines_are_cut() {
    let mut v = Vec::new();
    for i in 0..12 {
        v.push(init(i, vec![]));
    }
    let p = panel(&state(v));
    assert_eq!(p.lines.len(), 12);
    assert_eq!(p.lines[11].text, "+2 more");
}

#[test]
fn deterministic() {
    let a = panel(&typical()).render_text();
    let b = panel(&typical()).render_text();
    assert_eq!(a, b);
}

#[test]
fn golden_typical() {
    let expected = concat!(
        "== Board ==\n",
        "i  initiatives: 5, workers: 6, blocked: 2\n",
        "!  initiative 2: 1 of 2 workers blocked\n",
        "!! initiative 3: 1 of 1 workers blocked\n",
        "   running initiative 1: 1/2 done\n",
        "   queued initiative 4: no workers yet\n",
        "   done initiative 5: 1/1 done\n",
    );
    assert_eq!(panel(&typical()).render_text(), expected);
}

#[test]
fn golden_empty() {
    let expected = concat!("== Board ==\n", "   nothing here yet\n");
    assert_eq!(panel(&state(vec![])).render_text(), expected);
}
