//! CompletedLedger: Rust port of fsm/FleetCommandFsm/CompletedLedger.lean.
//!
//! JSON encoding (see the Lean header): state {"ledger": [entry], "live": [id]}, entry
//! {"at", "id", "repo"}, repo strings "acme/web-app" | "acme/api-core" | "acme/data-pipe".
//! A refusal is a value (an effect), never an error and never a panic.

use crate::json::Json;
use crate::vectors::Machine;

#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Repo {
    WebApp,
    ApiCore,
    DataPipe,
}

#[derive(Clone, Debug, PartialEq)]
pub struct Entry {
    pub id: i64,
    pub repo: Repo,
    pub tick: i64,
}

#[derive(Clone, Debug, PartialEq)]
pub struct State {
    pub ledger: Vec<Entry>,
    pub live: Vec<i64>,
}

#[derive(Clone, Debug, PartialEq)]
pub enum Action {
    Land { id: i64, repo: Repo, tick: i64 },
    Start { id: i64 },
    Cancel { id: i64 },
    CancelAll,
    Strip { now: i64, window: i64 },
}

#[derive(Clone, Debug, PartialEq)]
pub enum Effect {
    Appended(i64),
    Duplicate(i64),
    Started(i64),
    StartRefused(i64),
    Cancelled(i64),
    CancelRefused(i64),
    Drained(Vec<i64>),
    Strip(Vec<i64>),
}

fn recent(now: i64, window: i64, e: &Entry) -> bool {
    e.tick <= now && now <= e.tick.saturating_add(window)
}

fn strip_ids(now: i64, window: i64, ledger: &Vec<Entry>) -> Vec<i64> {
    let mut out: Vec<i64> = Vec::new();
    let mut i = ledger.len();
    while i > 0 {
        i -= 1;
        if recent(now, window, &ledger[i]) {
            out.push(ledger[i].id);
        }
    }
    out
}

fn in_ledger(s: &State, id: i64) -> bool {
    s.ledger.iter().any(|x| x.id == id)
}

pub fn step(state: &State, action: &Action) -> (State, Vec<Effect>) {
    match action {
        Action::Land { id, repo, tick } => {
            if in_ledger(state, *id) {
                return (state.clone(), vec![Effect::Duplicate(*id)]);
            }
            let mut ledger = state.ledger.clone();
            ledger.push(Entry { id: *id, repo: *repo, tick: *tick });
            let live: Vec<i64> = state.live.iter().cloned().filter(|j| *j != *id).collect();
            (State { ledger: ledger, live: live }, vec![Effect::Appended(*id)])
        }
        Action::Start { id } => {
            if state.live.contains(id) || in_ledger(state, *id) {
                return (state.clone(), vec![Effect::StartRefused(*id)]);
            }
            let mut live = state.live.clone();
            live.push(*id);
            (State { ledger: state.ledger.clone(), live: live }, vec![Effect::Started(*id)])
        }
        Action::Cancel { id } => {
            if state.live.contains(id) {
                let live: Vec<i64> = state.live.iter().cloned().filter(|j| *j != *id).collect();
                (State { ledger: state.ledger.clone(), live: live }, vec![Effect::Cancelled(*id)])
            } else {
                (state.clone(), vec![Effect::CancelRefused(*id)])
            }
        }
        Action::CancelAll => (
            State { ledger: state.ledger.clone(), live: Vec::new() },
            vec![Effect::Drained(state.live.clone())],
        ),
        Action::Strip { now, window } => (
            state.clone(),
            vec![Effect::Strip(strip_ids(*now, *window, &state.ledger))],
        ),
    }
}

// ---- JSON encoding ----

fn repo_to_str(r: Repo) -> &'static str {
    match r {
        Repo::WebApp => "acme/web-app",
        Repo::ApiCore => "acme/api-core",
        Repo::DataPipe => "acme/data-pipe",
    }
}

fn repo_from_str(s: &str) -> Result<Repo, String> {
    match s {
        "acme/web-app" => Ok(Repo::WebApp),
        "acme/api-core" => Ok(Repo::ApiCore),
        "acme/data-pipe" => Ok(Repo::DataPipe),
        _ => Err(format!("unknown repo: {}", s)),
    }
}

fn int_field(j: &Json, key: &str) -> Result<i64, String> {
    match j.get(key) {
        Some(v) => match v.as_i64() {
            Some(n) => {
                if n < 0 {
                    Err(format!("field {} must be a natural number", key))
                } else {
                    Ok(n)
                }
            }
            None => Err(format!("field {} must be an integer", key)),
        },
        None => Err(format!("missing field {}", key)),
    }
}

fn str_field(j: &Json, key: &str) -> Result<String, String> {
    match j.get(key) {
        Some(v) => match v.as_str() {
            Some(s) => Ok(s.to_string()),
            None => Err(format!("field {} must be a string", key)),
        },
        None => Err(format!("missing field {}", key)),
    }
}

fn ids_from_json(j: &Json) -> Result<Vec<i64>, String> {
    let arr = match j.as_arr() {
        Some(a) => a,
        None => return Err("expected an array of ids".to_string()),
    };
    let mut out: Vec<i64> = Vec::new();
    for v in arr.iter() {
        match v.as_i64() {
            Some(n) if n >= 0 => out.push(n),
            _ => return Err("id must be a natural number".to_string()),
        }
    }
    Ok(out)
}

fn ids_to_json(ids: &Vec<i64>) -> Json {
    Json::arr(ids.iter().map(|n| Json::Int(*n)).collect())
}

fn entry_from_json(j: &Json) -> Result<Entry, String> {
    if j.as_obj().is_none() {
        return Err("entry must be an object".to_string());
    }
    let repo = repo_from_str(&str_field(j, "repo")?)?;
    Ok(Entry { id: int_field(j, "id")?, repo: repo, tick: int_field(j, "at")? })
}

fn entry_to_json(e: &Entry) -> Json {
    Json::obj(vec![
        ("at", Json::Int(e.tick)),
        ("id", Json::Int(e.id)),
        ("repo", Json::str(repo_to_str(e.repo))),
    ])
}

pub fn state_from_json(j: &Json) -> Result<State, String> {
    if j.as_obj().is_none() {
        return Err("state must be an object".to_string());
    }
    let ledger_json = match j.get("ledger") {
        Some(v) => v,
        None => return Err("missing field ledger".to_string()),
    };
    let arr = match ledger_json.as_arr() {
        Some(a) => a,
        None => return Err("ledger must be an array".to_string()),
    };
    let mut ledger: Vec<Entry> = Vec::new();
    for e in arr.iter() {
        ledger.push(entry_from_json(e)?);
    }
    let live = match j.get("live") {
        Some(v) => ids_from_json(v)?,
        None => return Err("missing field live".to_string()),
    };
    Ok(State { ledger: ledger, live: live })
}

pub fn state_to_json(s: &State) -> Json {
    Json::obj(vec![
        ("ledger", Json::arr(s.ledger.iter().map(|e| entry_to_json(e)).collect())),
        ("live", ids_to_json(&s.live)),
    ])
}

pub fn action_from_json(j: &Json) -> Result<Action, String> {
    if j.as_obj().is_none() {
        return Err("action must be an object".to_string());
    }
    let kind = str_field(j, "kind")?;
    match kind.as_str() {
        "land" => {
            let repo = repo_from_str(&str_field(j, "repo")?)?;
            Ok(Action::Land { id: int_field(j, "id")?, repo: repo, tick: int_field(j, "at")? })
        }
        "start" => Ok(Action::Start { id: int_field(j, "id")? }),
        "cancel" => Ok(Action::Cancel { id: int_field(j, "id")? }),
        "cancelAll" => Ok(Action::CancelAll),
        "strip" => Ok(Action::Strip { now: int_field(j, "now")?, window: int_field(j, "window")? }),
        _ => Err(format!("unknown action kind: {}", kind)),
    }
}

pub fn action_to_json(a: &Action) -> Json {
    match a {
        Action::Land { id, repo, tick } => Json::obj(vec![
            ("at", Json::Int(*tick)),
            ("id", Json::Int(*id)),
            ("kind", Json::str("land")),
            ("repo", Json::str(repo_to_str(*repo))),
        ]),
        Action::Start { id } => Json::obj(vec![("id", Json::Int(*id)), ("kind", Json::str("start"))]),
        Action::Cancel { id } => Json::obj(vec![("id", Json::Int(*id)), ("kind", Json::str("cancel"))]),
        Action::CancelAll => Json::obj(vec![("kind", Json::str("cancelAll"))]),
        Action::Strip { now, window } => Json::obj(vec![
            ("kind", Json::str("strip")),
            ("now", Json::Int(*now)),
            ("window", Json::Int(*window)),
        ]),
    }
}

fn id_effect(kind: &str, id: i64) -> Json {
    Json::obj(vec![("id", Json::Int(id)), ("kind", Json::str(kind))])
}

pub fn effect_to_json(e: &Effect) -> Json {
    match e {
        Effect::Appended(i) => id_effect("appended", *i),
        Effect::Duplicate(i) => id_effect("duplicate", *i),
        Effect::Started(i) => id_effect("started", *i),
        Effect::StartRefused(i) => id_effect("startRefused", *i),
        Effect::Cancelled(i) => id_effect("cancelled", *i),
        Effect::CancelRefused(i) => id_effect("cancelRefused", *i),
        Effect::Drained(ids) => Json::obj(vec![("ids", ids_to_json(ids)), ("kind", Json::str("drained"))]),
        Effect::Strip(ids) => Json::obj(vec![("ids", ids_to_json(ids)), ("kind", Json::str("strip"))]),
    }
}

pub fn effect_from_json(j: &Json) -> Result<Effect, String> {
    if j.as_obj().is_none() {
        return Err("effect must be an object".to_string());
    }
    let kind = str_field(j, "kind")?;
    match kind.as_str() {
        "appended" => Ok(Effect::Appended(int_field(j, "id")?)),
        "duplicate" => Ok(Effect::Duplicate(int_field(j, "id")?)),
        "started" => Ok(Effect::Started(int_field(j, "id")?)),
        "startRefused" => Ok(Effect::StartRefused(int_field(j, "id")?)),
        "cancelled" => Ok(Effect::Cancelled(int_field(j, "id")?)),
        "cancelRefused" => Ok(Effect::CancelRefused(int_field(j, "id")?)),
        "drained" | "strip" => {
            let ids = match j.get("ids") {
                Some(v) => ids_from_json(v)?,
                None => return Err("missing field ids".to_string()),
            };
            if kind == "drained" {
                Ok(Effect::Drained(ids))
            } else {
                Ok(Effect::Strip(ids))
            }
        }
        _ => Err(format!("unknown effect kind: {}", kind)),
    }
}

pub struct CompletedLedgerMachine;

impl Machine for CompletedLedgerMachine {
    fn module(&self) -> &'static str {
        "CompletedLedger"
    }

    fn run(&self, initial: &Json, action: &Json) -> Result<(Json, Vec<Json>), String> {
        let s = state_from_json(initial)?;
        let a = action_from_json(action)?;
        let (ns, effects) = step(&s, &a);
        let out: Vec<Json> = effects.iter().map(|e| effect_to_json(e)).collect();
        Ok((state_to_json(&ns), out))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn e(id: i64, repo: Repo, tick: i64) -> Entry {
        Entry { id: id, repo: repo, tick: tick }
    }

    fn sample() -> State {
        State {
            ledger: vec![e(1, Repo::WebApp, 10), e(2, Repo::ApiCore, 20), e(3, Repo::DataPipe, 30)],
            live: vec![4, 5],
        }
    }

    fn all_actions() -> Vec<Action> {
        vec![
            Action::Land { id: 4, repo: Repo::WebApp, tick: 40 },
            Action::Land { id: 1, repo: Repo::WebApp, tick: 41 },
            Action::Start { id: 9 },
            Action::Start { id: 4 },
            Action::Cancel { id: 4 },
            Action::Cancel { id: 99 },
            Action::CancelAll,
            Action::Strip { now: 30, window: 10 },
        ]
    }

    // completed_ledger_monotonic
    #[test]
    fn monotonic_old_ledger_is_prefix() {
        let s = sample();
        for a in all_actions().iter() {
            let (n, _) = step(&s, a);
            assert!(n.ledger.len() >= s.ledger.len());
            assert_eq!(&n.ledger[0..s.ledger.len()], &s.ledger[..]);
        }
    }

    // just_landed_recency_exact
    #[test]
    fn recency_is_inclusive_and_strip_is_newest_first() {
        let en = e(1, Repo::WebApp, 10);
        assert!(recent(10, 5, &en));
        assert!(recent(15, 5, &en));
        assert!(!recent(9, 5, &en));
        assert!(!recent(16, 5, &en));
        let (n, fx) = step(&sample(), &Action::Strip { now: 30, window: 20 });
        assert_eq!(n, sample());
        assert_eq!(fx, vec![Effect::Strip(vec![3, 2, 1])]);
        let (_, fx2) = step(&sample(), &Action::Strip { now: 31, window: 20 });
        assert_eq!(fx2, vec![Effect::Strip(vec![3, 2])]);
    }

    #[test]
    fn huge_window_does_not_overflow() {
        let s = State { ledger: vec![e(1, Repo::WebApp, 1)], live: vec![] };
        let (_, fx) = step(&s, &Action::Strip { now: 5, window: i64::MAX });
        assert_eq!(fx, vec![Effect::Strip(vec![1])]);
    }

    // cancel_never_erases_landed_work
    #[test]
    fn cancel_and_cancel_all_keep_the_ledger() {
        let s = sample();
        let (a, _) = step(&s, &Action::Cancel { id: 4 });
        let (b, fx) = step(&s, &Action::CancelAll);
        assert_eq!(a.ledger, s.ledger);
        assert_eq!(b.ledger, s.ledger);
        assert_eq!(b.live, Vec::<i64>::new());
        assert_eq!(fx, vec![Effect::Drained(vec![4, 5])]);
    }

    #[test]
    fn double_land_is_idempotent() {
        let s = State { ledger: vec![], live: vec![1] };
        let a = Action::Land { id: 1, repo: Repo::WebApp, tick: 5 };
        let (s1, f1) = step(&s, &a);
        let (s2, f2) = step(&s1, &a);
        assert_eq!(f1, vec![Effect::Appended(1)]);
        assert_eq!(f2, vec![Effect::Duplicate(1)]);
        assert_eq!(s1, s2);
    }

    #[test]
    fn refusals_are_values() {
        let s = sample();
        let (n, fx) = step(&s, &Action::Start { id: 1 });
        assert_eq!(n, s);
        assert_eq!(fx, vec![Effect::StartRefused(1)]);
        let (n2, fx2) = step(&s, &Action::Cancel { id: 77 });
        assert_eq!(n2, s);
        assert_eq!(fx2, vec![Effect::CancelRefused(77)]);
    }

    #[test]
    fn malformed_payload_fails_closed() {
        let m = CompletedLedgerMachine;
        let st = Json::parse("{\"ledger\": [], \"live\": []}").unwrap();
        let bad = Json::parse("{\"kind\": \"explode\"}").unwrap();
        assert!(m.run(&st, &bad).is_err());
        let bad2 = Json::parse("{\"kind\": \"land\", \"id\": 1, \"repo\": \"nope\", \"at\": 1}").unwrap();
        assert!(m.run(&st, &bad2).is_err());
        let bad3 = Json::parse("{\"ledger\": 3}").unwrap();
        let ok = Json::parse("{\"kind\": \"cancelAll\"}").unwrap();
        assert!(m.run(&bad3, &ok).is_err());
    }

    #[test]
    fn json_round_trip() {
        let s = sample();
        assert_eq!(state_from_json(&state_to_json(&s)).unwrap(), s);
        for a in all_actions().iter() {
            assert_eq!(&action_from_json(&action_to_json(a)).unwrap(), a);
        }
        let fx = Effect::Drained(vec![1, 2]);
        assert_eq!(effect_from_json(&effect_to_json(&fx)).unwrap(), fx);
    }
}
