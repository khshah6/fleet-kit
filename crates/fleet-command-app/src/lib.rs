#![forbid(unsafe_code)]
//! Shared snapshot, panels and text rendering for the Fleet Command apps.
use fleet_command_core::canonicalviewmodel;
use fleet_command_core::completedledger;
use fleet_command_core::decisioncustody;
use fleet_command_core::dispatchqueue;
use fleet_command_core::fleetliveness;
use fleet_command_core::initiativelifecycle;
use fleet_command_core::initiativeprogress;
use fleet_command_core::scopedcosthread;
use fleet_command_views::Panel;

pub mod snapshot_json;

#[derive(Clone, Debug, PartialEq)]
pub struct Snapshot {
    pub board: canonicalviewmodel::State,
    pub life: initiativelifecycle::State,
    pub progress: initiativeprogress::State,
    pub queue: dispatchqueue::State,
    pub decisions: decisioncustody::State,
    pub liveness: fleetliveness::State,
    pub thread: scopedcosthread::State,
    pub ledger: completedledger::State,
}

pub fn demo_snapshot() -> Snapshot {
    Snapshot {
        board: demo_board(),
        life: initiativelifecycle::State {
            status: initiativelifecycle::Status::Active,
            rev: 3,
            note: 0,
            drafts: vec![initiativelifecycle::Draft { id: 1, approved: true }],
            queue: vec![101, 102],
            held: vec![],
            workers: vec![7],
            ledger: vec![100],
        },
        progress: initiativeprogress::State { filled: 2, verified: 2, blocked: false },
        queue: dispatchqueue::State {
            queue: vec![
                dispatchqueue::Item { cid: 101, prio: 1, target: dispatchqueue::Target::WebApp },
                dispatchqueue::Item { cid: 102, prio: 2, target: dispatchqueue::Target::ApiCore },
            ],
            seen: vec![101, 102],
        },
        decisions: decisioncustody::State {
            cos: Some(decisioncustody::Exc { topic: 5, ver: 1, submitted: true }),
            caretaker: None,
            worker: None,
            orders: vec![],
        },
        liveness: fleetliveness::State {
            rows: vec![
                fleetliveness::Row {
                    id: 7,
                    beat: fleetliveness::Beat::Fresh,
                    act: fleetliveness::Act::Busy,
                    owner: true,
                },
                fleetliveness::Row {
                    id: 8,
                    beat: fleetliveness::Beat::Stale,
                    act: fleetliveness::Act::Idle,
                    owner: false,
                },
            ],
            pill: fleetliveness::Sev::Silent,
        },
        thread: scopedcosthread::State {
            drafts: vec![scopedcosthread::Draft { id: 1, entity: 10, rev: 1, launched: false }],
        },
        ledger: completedledger::State {
            ledger: vec![
                completedledger::Entry { id: 90, repo: completedledger::Repo::WebApp, tick: 10 },
                completedledger::Entry { id: 91, repo: completedledger::Repo::ApiCore, tick: 12 },
            ],
            live: vec![],
        },
    }
}

/// The six panels in the order of `fleet_command_views::PANEL_IDS`.
pub fn panels(s: &Snapshot) -> Vec<Panel> {
    vec![
        fleet_command_views::board::panel(&s.board),
        fleet_command_views::overview::panel(&s.life, &s.progress),
        fleet_command_views::dispatch::panel(&s.queue),
        fleet_command_views::decisions::panel(&s.decisions),
        fleet_command_views::health::panel(&s.liveness),
        fleet_command_views::thread::panel(&s.thread, &s.ledger),
    ]
}

/// The empty board: no initiatives, home view, no focus.
pub fn empty_board() -> canonicalviewmodel::State {
    canonicalviewmodel::State {
        model: canonicalviewmodel::Model { initiatives: Vec::new() },
        ui: canonicalviewmodel::Ui { view: canonicalviewmodel::View::Home, focus: None },
    }
}

fn demo_worker(wid: i64, stage: canonicalviewmodel::Stage, repo: canonicalviewmodel::Repo) -> canonicalviewmodel::Worker {
    canonicalviewmodel::Worker { wid: wid, stage: stage, repo: repo }
}

pub fn demo_board() -> canonicalviewmodel::State {
    use canonicalviewmodel::{Initiative, Model, Repo, Stage, State, Ui, View};
    State {
        model: Model {
            initiatives: vec![
                Initiative {
                    iid: 1,
                    cid: 11,
                    workers: vec![
                        demo_worker(1, Stage::Running, Repo::WebApp),
                        demo_worker(2, Stage::Done, Repo::ApiCore),
                    ],
                },
                Initiative {
                    iid: 2,
                    cid: 12,
                    workers: vec![
                        demo_worker(3, Stage::Blocked, Repo::DataPipe),
                        demo_worker(4, Stage::Running, Repo::WebApp),
                    ],
                },
                Initiative { iid: 3, cid: 13, workers: vec![] },
            ],
        },
        ui: Ui { view: View::Home, focus: None },
    }
}

pub fn render_all(s: &Snapshot) -> String {
    let mut texts: Vec<String> = Vec::new();
    for p in panels(s).iter() {
        texts.push(p.render_text());
    }
    texts.join("\n")
}

fn usage() -> String {
    let mut u = String::new();
    u.push_str("usage: fleet-command [--text | --list | --panel <id> | --help]\n");
    u.push_str("  --text        print all panels (default)\n");
    u.push_str("  --list        print the panel ids, one per line\n");
    u.push_str("  --panel <id>  print one panel\n");
    u.push_str("  --snapshot <path>  render from a snapshot JSON file (with --text, --list or --panel)\n");
    u.push_str("  --dump-demo   print the demo snapshot as JSON\n");
    u.push_str("  --help        print this text\n");
    u
}

fn list_ids() -> String {
    let mut out = String::new();
    for id in fleet_command_views::PANEL_IDS.iter() {
        out.push_str(id);
        out.push('\n');
    }
    out
}

pub fn run(args: &[String]) -> (i32, String) {
    dispatch(args, &demo_snapshot())
}

fn dispatch(args: &[String], snap: &Snapshot) -> (i32, String) {
    if args.is_empty() {
        return (0, render_all(snap));
    }
    let first = args[0].as_str();
    if first == "--text" && args.len() == 1 {
        return (0, render_all(snap));
    }
    if first == "--list" && args.len() == 1 {
        return (0, list_ids());
    }
    if first == "--help" && args.len() == 1 {
        return (0, usage());
    }
    if first == "--panel" && args.len() == 2 {
        let want = args[1].as_str();
        for p in panels(snap).iter() {
            if p.id == want {
                return (0, p.render_text());
            }
        }
        let mut msg = format!("unknown panel: {}\nvalid panels:\n", want);
        msg.push_str(&list_ids());
        return (2, msg);
    }
    (2, usage())
}

/// Like `run`, but `--snapshot <path>` renders from `snapshot_text` (the file content read by the caller).
pub fn run_with_snapshot(args: &[String], snapshot_text: Option<&str>) -> (i32, String) {
    if args.len() == 1 && args[0] == "--dump-demo" {
        let mut out = snapshot_json::snapshot_to_json(&demo_snapshot());
        out.push('\n');
        return (0, out);
    }
    let i = match snapshot_index(args) {
        Some(i) => i,
        None => return run(args),
    };
    if i + 1 >= args.len() {
        return (2, "--snapshot needs a path\n".to_string());
    }
    let text = match snapshot_text {
        Some(t) => t,
        None => return (2, "snapshot unreadable\n".to_string()),
    };
    let snap = match snapshot_json::snapshot_from_json(text) {
        Ok(s) => s,
        Err(e) => return (2, format!("{}\n", e)),
    };
    let mut rest: Vec<String> = Vec::new();
    for (j, a) in args.iter().enumerate() {
        if j != i && j != i + 1 {
            rest.push(a.clone());
        }
    }
    dispatch(&rest, &snap)
}

fn snapshot_index(args: &[String]) -> Option<usize> {
    args.iter().position(|a| a == "--snapshot")
}

/// Reads the file named by `--snapshot <path>`; on a read error prints it to stderr and exits 2.
pub fn snapshot_arg_or_exit(args: &[String]) -> Option<String> {
    let i = snapshot_index(args)?;
    let path = args.get(i + 1)?;
    match std::fs::read_to_string(path) {
        Ok(t) => Some(t),
        Err(e) => {
            eprintln!("cannot read {}: {}", path, e);
            std::process::exit(2);
        }
    }
}
