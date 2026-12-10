//! InitiativeLifecycle: a port of fsm/FleetCommandFsm/InitiativeLifecycle.lean.
//! A refusal is a value (an effect), never a panic. Std only.

use crate::json::Json;
use crate::vectors::Machine;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Status {
    Draft,
    Discovery,
    Ready,
    Active,
    Paused,
    Done,
    Cancelled,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Draft {
    pub id: i64,
    pub approved: bool,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct State {
    pub status: Status,
    pub rev: i64,
    pub note: i64,
    pub drafts: Vec<Draft>,
    pub queue: Vec<i64>,
    pub held: Vec<i64>,
    pub workers: Vec<i64>,
    pub ledger: Vec<i64>,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Action {
    AddDraft(i64),
    ApproveDraft(i64),
    Edit(i64, i64),
    StartDiscovery,
    FinishDiscovery,
    MarkReady,
    Activate,
    Enqueue(i64),
    DispatchNext,
    Complete(i64),
    Pause,
    Resume,
    Finish,
    Cancel,
    StandingOrder(String),
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Effect {
    DraftAdded(i64),
    DraftApproved(i64),
    Edited(i64),
    Conflict(i64),
    DiscoveryStarted,
    DiscoveryFinished,
    Readied,
    Activated,
    Queued(i64),
    Dispatched(i64),
    Completed(i64),
    Halted,
    Resumed,
    Closed,
    Stopped,
    Drained(i64),
    ReadOnly,
    BadStatus,
    Duplicate(i64),
    Unknown(i64),
    NotApproved,
    Unapproved(i64),
    EmptyQueue,
    NotDrained,
    NotAnOrder,
}

fn is_terminal(s: Status) -> bool {
    s == Status::Done || s == Status::Cancelled
}

fn mutates(a: &Action) -> bool {
    match a {
        Action::AddDraft(_) => true,
        Action::ApproveDraft(_) => true,
        Action::Edit(_, _) => true,
        Action::Enqueue(_) => true,
        Action::DispatchNext => true,
        Action::Complete(_) => true,
        _ => false,
    }
}

fn has_draft(ds: &Vec<Draft>, i: i64) -> bool {
    ds.iter().any(|d| d.id == i)
}

fn is_approved(ds: &Vec<Draft>, i: i64) -> bool {
    ds.iter().any(|d| d.id == i && d.approved)
}

fn has_approved(ds: &Vec<Draft>) -> bool {
    ds.iter().any(|d| d.approved)
}

/// The exact words of the Standing Orders.
pub fn order_of(w: &str) -> Option<Action> {
    if w == "pause" {
        Some(Action::Pause)
    } else if w == "resume" {
        Some(Action::Resume)
    } else if w == "cancel" {
        Some(Action::Cancel)
    } else {
        None
    }
}

fn resolve(a: &Action) -> Option<Action> {
    match a {
        Action::StandingOrder(w) => order_of(w),
        other => Some(other.clone()),
    }
}

fn refuse(s: &State, e: Effect) -> (State, Vec<Effect>) {
    (s.clone(), vec![e])
}

fn do_cancel(s: &State) -> (State, Vec<Effect>) {
    let mut n = s.clone();
    n.status = Status::Cancelled;
    n.queue = Vec::new();
    n.held = Vec::new();
    n.workers = Vec::new();
    let mut fx = vec![Effect::Stopped];
    for w in s.workers.iter() {
        fx.push(Effect::Drained(*w));
    }
    (n, fx)
}

fn run(s: &State, b: &Action) -> (State, Vec<Effect>) {
    if s.status == Status::Discovery && mutates(b) {
        return refuse(s, Effect::ReadOnly);
    }
    let mut n = s.clone();
    match b {
        Action::AddDraft(i) => {
            if s.status != Status::Draft {
                return refuse(s, Effect::BadStatus);
            }
            if has_draft(&s.drafts, *i) {
                return refuse(s, Effect::Duplicate(*i));
            }
            n.drafts.push(Draft { id: *i, approved: false });
            n.rev = s.rev + 1;
            (n, vec![Effect::DraftAdded(*i)])
        }
        Action::ApproveDraft(i) => {
            if s.status != Status::Draft {
                return refuse(s, Effect::BadStatus);
            }
            if !has_draft(&s.drafts, *i) {
                return refuse(s, Effect::Unknown(*i));
            }
            for d in n.drafts.iter_mut() {
                if d.id == *i {
                    d.approved = true;
                }
            }
            n.rev = s.rev + 1;
            (n, vec![Effect::DraftApproved(*i)])
        }
        Action::Edit(e, note) => {
            if *e == s.rev {
                n.note = *note;
                n.rev = s.rev + 1;
                (n, vec![Effect::Edited(s.rev + 1)])
            } else {
                refuse(s, Effect::Conflict(s.rev))
            }
        }
        Action::StartDiscovery => {
            if s.status == Status::Draft {
                n.status = Status::Discovery;
                (n, vec![Effect::DiscoveryStarted])
            } else {
                refuse(s, Effect::BadStatus)
            }
        }
        Action::FinishDiscovery => {
            if s.status == Status::Discovery {
                n.status = Status::Draft;
                (n, vec![Effect::DiscoveryFinished])
            } else {
                refuse(s, Effect::BadStatus)
            }
        }
        Action::MarkReady => {
            if s.status != Status::Draft {
                return refuse(s, Effect::BadStatus);
            }
            if has_approved(&s.drafts) {
                n.status = Status::Ready;
                (n, vec![Effect::Readied])
            } else {
                refuse(s, Effect::NotApproved)
            }
        }
        Action::Activate => {
            if s.status == Status::Ready {
                n.status = Status::Active;
                (n, vec![Effect::Activated])
            } else {
                refuse(s, Effect::BadStatus)
            }
        }
        Action::Enqueue(i) => {
            if !is_approved(&s.drafts, *i) {
                return refuse(s, Effect::Unapproved(*i));
            }
            if s.status != Status::Active {
                return refuse(s, Effect::BadStatus);
            }
            if s.queue.contains(i) || s.workers.contains(i) || s.ledger.contains(i) {
                return refuse(s, Effect::Duplicate(*i));
            }
            n.queue.push(*i);
            (n, vec![Effect::Queued(*i)])
        }
        Action::DispatchNext => {
            if s.status != Status::Active {
                return refuse(s, Effect::BadStatus);
            }
            if s.queue.is_empty() {
                return refuse(s, Effect::EmptyQueue);
            }
            let d = n.queue.remove(0);
            n.workers.push(d);
            (n, vec![Effect::Dispatched(d)])
        }
        Action::Complete(i) => {
            if s.status != Status::Active && s.status != Status::Paused {
                return refuse(s, Effect::BadStatus);
            }
            if !s.workers.contains(i) {
                return refuse(s, Effect::Unknown(*i));
            }
            n.workers = s.workers.iter().cloned().filter(|x| *x != *i).collect();
            n.ledger.push(*i);
            (n, vec![Effect::Completed(*i)])
        }
        Action::Pause => {
            if s.status == Status::Active {
                n.status = Status::Paused;
                n.held = s.queue.clone();
                n.queue = Vec::new();
                (n, vec![Effect::Halted])
            } else {
                refuse(s, Effect::BadStatus)
            }
        }
        Action::Resume => {
            if s.status == Status::Paused {
                n.status = Status::Active;
                n.queue = s.held.clone();
                n.held = Vec::new();
                (n, vec![Effect::Resumed])
            } else {
                refuse(s, Effect::BadStatus)
            }
        }
        Action::Finish => {
            if s.status != Status::Active {
                return refuse(s, Effect::BadStatus);
            }
            if s.queue.is_empty() && s.workers.is_empty() {
                n.status = Status::Done;
                (n, vec![Effect::Closed])
            } else {
                refuse(s, Effect::NotDrained)
            }
        }
        Action::Cancel => do_cancel(s),
        Action::StandingOrder(_) => refuse(s, Effect::NotAnOrder),
    }
}

/// One step of the lifecycle: a faithful port of the Lean `step`.
pub fn step(s: &State, a: &Action) -> (State, Vec<Effect>) {
    if is_terminal(s.status) {
        return refuse(s, Effect::BadStatus);
    }
    match resolve(a) {
        None => refuse(s, Effect::NotAnOrder),
        Some(b) => run(s, &b),
    }
}

// ---------------------------------------------------------------- JSON

fn status_name(s: Status) -> &'static str {
    match s {
        Status::Draft => "draft",
        Status::Discovery => "discovery",
        Status::Ready => "ready",
        Status::Active => "active",
        Status::Paused => "paused",
        Status::Done => "done",
        Status::Cancelled => "cancelled",
    }
}

fn status_of(name: &str) -> Result<Status, String> {
    match name {
        "draft" => Ok(Status::Draft),
        "discovery" => Ok(Status::Discovery),
        "ready" => Ok(Status::Ready),
        "active" => Ok(Status::Active),
        "paused" => Ok(Status::Paused),
        "done" => Ok(Status::Done),
        "cancelled" => Ok(Status::Cancelled),
        other => Err(format!("unknown status {}", other)),
    }
}

fn nat_field(j: &Json, key: &str) -> Result<i64, String> {
    match j.get(key) {
        Some(v) => match v.as_i64() {
            Some(n) if n >= 0 => Ok(n),
            _ => Err(format!("field {} is not a natural number", key)),
        },
        None => Err(format!("missing field {}", key)),
    }
}

fn nat_list(j: &Json, key: &str) -> Result<Vec<i64>, String> {
    let arr = match j.get(key) {
        Some(v) => match v.as_arr() {
            Some(a) => a,
            None => return Err(format!("field {} is not a list", key)),
        },
        None => return Err(format!("missing field {}", key)),
    };
    let mut out = Vec::new();
    for x in arr.iter() {
        match x.as_i64() {
            Some(n) if n >= 0 => out.push(n),
            _ => return Err(format!("field {} holds a non-natural", key)),
        }
    }
    Ok(out)
}

fn kind_of(j: &Json) -> Result<String, String> {
    match j.get("kind") {
        Some(k) => match k.as_str() {
            Some(s) => Ok(s.to_string()),
            None => Err("kind is not a string".to_string()),
        },
        None => Err("missing kind".to_string()),
    }
}

fn int_list(xs: &Vec<i64>) -> Json {
    Json::arr(xs.iter().map(|x| Json::Int(*x)).collect())
}

pub fn state_from_json(j: &Json) -> Result<State, String> {
    let status = match j.get("status").and_then(|v| v.as_str()) {
        Some(s) => status_of(s)?,
        None => return Err("missing or malformed status".to_string()),
    };
    let ds = match j.get("drafts").and_then(|v| v.as_arr()) {
        Some(a) => a,
        None => return Err("missing or malformed drafts".to_string()),
    };
    let mut drafts = Vec::new();
    for d in ds.iter() {
        let id = nat_field(d, "id")?;
        let approved = match d.get("approved").and_then(|v| v.as_bool()) {
            Some(b) => b,
            None => return Err("draft approved is not a bool".to_string()),
        };
        drafts.push(Draft { id: id, approved: approved });
    }
    Ok(State {
        status: status,
        rev: nat_field(j, "rev")?,
        note: nat_field(j, "note")?,
        drafts: drafts,
        queue: nat_list(j, "queue")?,
        held: nat_list(j, "held")?,
        workers: nat_list(j, "workers")?,
        ledger: nat_list(j, "ledger")?,
    })
}

pub fn state_to_json(s: &State) -> Json {
    let ds: Vec<Json> = s
        .drafts
        .iter()
        .map(|d| Json::obj(vec![("approved", Json::Bool(d.approved)), ("id", Json::Int(d.id))]))
        .collect();
    Json::obj(vec![
        ("drafts", Json::arr(ds)),
        ("held", int_list(&s.held)),
        ("ledger", int_list(&s.ledger)),
        ("note", Json::Int(s.note)),
        ("queue", int_list(&s.queue)),
        ("rev", Json::Int(s.rev)),
        ("status", Json::str(status_name(s.status))),
        ("workers", int_list(&s.workers)),
    ])
}

pub fn action_from_json(j: &Json) -> Result<Action, String> {
    let k = kind_of(j)?;
    match k.as_str() {
        "addDraft" => Ok(Action::AddDraft(nat_field(j, "id")?)),
        "approveDraft" => Ok(Action::ApproveDraft(nat_field(j, "id")?)),
        "enqueue" => Ok(Action::Enqueue(nat_field(j, "id")?)),
        "complete" => Ok(Action::Complete(nat_field(j, "id")?)),
        "edit" => Ok(Action::Edit(nat_field(j, "etag")?, nat_field(j, "note")?)),
        "standingOrder" => match j.get("word").and_then(|v| v.as_str()) {
            Some(w) => Ok(Action::StandingOrder(w.to_string())),
            None => Err("standingOrder needs a string word".to_string()),
        },
        "startDiscovery" => Ok(Action::StartDiscovery),
        "finishDiscovery" => Ok(Action::FinishDiscovery),
        "markReady" => Ok(Action::MarkReady),
        "activate" => Ok(Action::Activate),
        "dispatchNext" => Ok(Action::DispatchNext),
        "pause" => Ok(Action::Pause),
        "resume" => Ok(Action::Resume),
        "finish" => Ok(Action::Finish),
        "cancel" => Ok(Action::Cancel),
        other => Err(format!("unknown action kind {}", other)),
    }
}

pub fn action_to_json(a: &Action) -> Json {
    let with_id = |k: &str, i: i64| Json::obj(vec![("id", Json::Int(i)), ("kind", Json::str(k))]);
    let bare = |k: &str| Json::obj(vec![("kind", Json::str(k))]);
    match a {
        Action::AddDraft(i) => with_id("addDraft", *i),
        Action::ApproveDraft(i) => with_id("approveDraft", *i),
        Action::Enqueue(i) => with_id("enqueue", *i),
        Action::Complete(i) => with_id("complete", *i),
        Action::Edit(e, n) => Json::obj(vec![
            ("etag", Json::Int(*e)),
            ("kind", Json::str("edit")),
            ("note", Json::Int(*n)),
        ]),
        Action::StandingOrder(w) => {
            Json::obj(vec![("kind", Json::str("standingOrder")), ("word", Json::str(w))])
        }
        Action::StartDiscovery => bare("startDiscovery"),
        Action::FinishDiscovery => bare("finishDiscovery"),
        Action::MarkReady => bare("markReady"),
        Action::Activate => bare("activate"),
        Action::DispatchNext => bare("dispatchNext"),
        Action::Pause => bare("pause"),
        Action::Resume => bare("resume"),
        Action::Finish => bare("finish"),
        Action::Cancel => bare("cancel"),
    }
}

pub fn effect_from_json(j: &Json) -> Result<Effect, String> {
    let k = kind_of(j)?;
    let bare = |e: Effect| -> Result<Effect, String> { Ok(e) };
    match k.as_str() {
        "draftAdded" => Ok(Effect::DraftAdded(nat_field(j, "n")?)),
        "draftApproved" => Ok(Effect::DraftApproved(nat_field(j, "n")?)),
        "edited" => Ok(Effect::Edited(nat_field(j, "n")?)),
        "conflict" => Ok(Effect::Conflict(nat_field(j, "n")?)),
        "queued" => Ok(Effect::Queued(nat_field(j, "n")?)),
        "dispatched" => Ok(Effect::Dispatched(nat_field(j, "n")?)),
        "completed" => Ok(Effect::Completed(nat_field(j, "n")?)),
        "drained" => Ok(Effect::Drained(nat_field(j, "n")?)),
        "duplicate" => Ok(Effect::Duplicate(nat_field(j, "n")?)),
        "unknown" => Ok(Effect::Unknown(nat_field(j, "n")?)),
        "unapproved" => Ok(Effect::Unapproved(nat_field(j, "n")?)),
        "discoveryStarted" => bare(Effect::DiscoveryStarted),
        "discoveryFinished" => bare(Effect::DiscoveryFinished),
        "readied" => bare(Effect::Readied),
        "activated" => bare(Effect::Activated),
        "halted" => bare(Effect::Halted),
        "resumed" => bare(Effect::Resumed),
        "closed" => bare(Effect::Closed),
        "stopped" => bare(Effect::Stopped),
        "readOnly" => bare(Effect::ReadOnly),
        "badStatus" => bare(Effect::BadStatus),
        "notApproved" => bare(Effect::NotApproved),
        "emptyQueue" => bare(Effect::EmptyQueue),
        "notDrained" => bare(Effect::NotDrained),
        "notAnOrder" => bare(Effect::NotAnOrder),
        other => Err(format!("unknown effect kind {}", other)),
    }
}

pub fn effect_to_json(e: &Effect) -> Json {
    let with_n = |k: &str, n: i64| Json::obj(vec![("kind", Json::str(k)), ("n", Json::Int(n))]);
    let bare = |k: &str| Json::obj(vec![("kind", Json::str(k))]);
    match e {
        Effect::DraftAdded(n) => with_n("draftAdded", *n),
        Effect::DraftApproved(n) => with_n("draftApproved", *n),
        Effect::Edited(n) => with_n("edited", *n),
        Effect::Conflict(n) => with_n("conflict", *n),
        Effect::Queued(n) => with_n("queued", *n),
        Effect::Dispatched(n) => with_n("dispatched", *n),
        Effect::Completed(n) => with_n("completed", *n),
        Effect::Drained(n) => with_n("drained", *n),
        Effect::Duplicate(n) => with_n("duplicate", *n),
        Effect::Unknown(n) => with_n("unknown", *n),
        Effect::Unapproved(n) => with_n("unapproved", *n),
        Effect::DiscoveryStarted => bare("discoveryStarted"),
        Effect::DiscoveryFinished => bare("discoveryFinished"),
        Effect::Readied => bare("readied"),
        Effect::Activated => bare("activated"),
        Effect::Halted => bare("halted"),
        Effect::Resumed => bare("resumed"),
        Effect::Closed => bare("closed"),
        Effect::Stopped => bare("stopped"),
        Effect::ReadOnly => bare("readOnly"),
        Effect::BadStatus => bare("badStatus"),
        Effect::NotApproved => bare("notApproved"),
        Effect::EmptyQueue => bare("emptyQueue"),
        Effect::NotDrained => bare("notDrained"),
        Effect::NotAnOrder => bare("notAnOrder"),
    }
}

pub struct InitiativeLifecycleMachine;

impl Machine for InitiativeLifecycleMachine {
    fn module(&self) -> &'static str {
        "InitiativeLifecycle"
    }

    fn run(&self, initial: &Json, action: &Json) -> Result<(Json, Vec<Json>), String> {
        let s = state_from_json(initial)?;
        let a = action_from_json(action)?;
        let (n, fx) = step(&s, &a);
        let effects: Vec<Json> = fx.iter().map(|e| effect_to_json(e)).collect();
        Ok((state_to_json(&n), effects))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn st(status: Status) -> State {
        State {
            status: status,
            rev: 3,
            note: 0,
            drafts: vec![
                Draft { id: 1, approved: true },
                Draft { id: 2, approved: true },
                Draft { id: 3, approved: false },
            ],
            queue: vec![2],
            held: vec![],
            workers: vec![1],
            ledger: vec![4],
        }
    }

    #[test]
    fn discovery_is_read_only() {
        let s = st(Status::Discovery);
        let acts = vec![
            Action::AddDraft(9),
            Action::ApproveDraft(3),
            Action::Edit(3, 5),
            Action::Enqueue(1),
            Action::DispatchNext,
            Action::Complete(1),
        ];
        for a in acts.iter() {
            let (n, fx) = step(&s, a);
            assert_eq!(n, s);
            assert_eq!(fx, vec![Effect::ReadOnly]);
        }
        let (n, _) = step(&s, &Action::FinishDiscovery);
        assert_eq!(n.status, Status::Draft);
    }

    #[test]
    fn pause_stops_new_dispatches() {
        let s = st(Status::Paused);
        assert_eq!(step(&s, &Action::DispatchNext).0, s);
        assert_eq!(step(&s, &Action::Enqueue(1)).0, s);
    }

    #[test]
    fn resume_restores_exact_queue() {
        let s = st(Status::Active);
        let (p, _) = step(&s, &Action::Pause);
        assert_eq!(p.held, vec![2]);
        assert!(p.queue.is_empty());
        let (r, _) = step(&p, &Action::Resume);
        assert_eq!(r.queue, s.queue);
        assert_eq!(r.workers, s.workers);
        assert_eq!(r.ledger, s.ledger);
    }

    #[test]
    fn cancel_is_terminal_and_drains_workers() {
        let mut s = st(Status::Active);
        s.workers = vec![1, 5];
        let (n, fx) = step(&s, &Action::Cancel);
        assert_eq!(n.status, Status::Cancelled);
        assert!(n.workers.is_empty() && n.queue.is_empty() && n.held.is_empty());
        assert_eq!(fx, vec![Effect::Stopped, Effect::Drained(1), Effect::Drained(5)]);
        let (m, fx2) = step(&n, &Action::AddDraft(7));
        assert_eq!(m, n);
        assert_eq!(fx2, vec![Effect::BadStatus]);
    }

    #[test]
    fn cancel_preserves_completed_ledger() {
        let s = st(Status::Paused);
        let (n, _) = step(&s, &Action::Cancel);
        assert_eq!(n.ledger, s.ledger);
        assert_eq!(n.drafts, s.drafts);
    }

    #[test]
    fn unapproved_draft_never_dispatches() {
        let s = st(Status::Active);
        let (n, fx) = step(&s, &Action::Enqueue(3));
        assert_eq!(n.queue, s.queue);
        assert_eq!(n.workers, s.workers);
        assert_eq!(fx, vec![Effect::Unapproved(3)]);
    }

    #[test]
    fn optimistic_etag_prevents_clobber() {
        let s = st(Status::Draft);
        let (n, fx) = step(&s, &Action::Edit(2, 9));
        assert_eq!(n, s);
        assert_eq!(fx, vec![Effect::Conflict(3)]);
        let (ok, fx2) = step(&s, &Action::Edit(3, 9));
        assert_eq!(ok.note, 9);
        assert_eq!(ok.rev, 4);
        assert_eq!(fx2, vec![Effect::Edited(4)]);
        // a retry with the stale etag now conflicts
        assert_eq!(step(&ok, &Action::Edit(3, 1)).1, vec![Effect::Conflict(4)]);
    }

    #[test]
    fn standing_order_exact_words() {
        assert_eq!(order_of("pause"), Some(Action::Pause));
        assert_eq!(order_of("resume"), Some(Action::Resume));
        assert_eq!(order_of("cancel"), Some(Action::Cancel));
        for w in vec!["Pause", "pause now", "", " pause", "stop"] {
            assert_eq!(order_of(w), None);
            let s = st(Status::Active);
            let (n, fx) = step(&s, &Action::StandingOrder(w.to_string()));
            assert_eq!(n, s);
            assert_eq!(fx, vec![Effect::NotAnOrder]);
        }
    }

    #[test]
    fn double_enqueue_is_idempotent() {
        let s = st(Status::Active);
        let (a, _) = step(&s, &Action::Enqueue(1));
        assert_eq!(a, s);
        let (b, _) = step(&s, &Action::Enqueue(2));
        assert_eq!(b, s);
    }

    #[test]
    fn terminal_refuses_everything() {
        let s = st(Status::Done);
        let (n, fx) = step(&s, &Action::Cancel);
        assert_eq!(n, s);
        assert_eq!(fx, vec![Effect::BadStatus]);
    }

    #[test]
    fn malformed_payload_fails_closed() {
        let m = InitiativeLifecycleMachine;
        let good = state_to_json(&st(Status::Active));
        assert!(m.run(&good, &Json::obj(vec![("kind", Json::str("explode"))])).is_err());
        assert!(m.run(&Json::obj(vec![]), &Json::obj(vec![("kind", Json::str("pause"))])).is_err());
        let bad = Json::obj(vec![("kind", Json::str("addDraft")), ("id", Json::str("x"))]);
        assert!(m.run(&good, &bad).is_err());
        let ok = m.run(&good, &Json::obj(vec![("kind", Json::str("pause"))]));
        assert!(ok.is_ok());
    }

    #[test]
    fn json_round_trip() {
        let s = st(Status::Paused);
        assert_eq!(state_from_json(&state_to_json(&s)), Ok(s));
        let a = Action::Edit(1, 2);
        assert_eq!(action_from_json(&action_to_json(&a)), Ok(a));
        let e = Effect::Drained(4);
        assert_eq!(effect_from_json(&effect_to_json(&e)), Ok(e));
    }
}
