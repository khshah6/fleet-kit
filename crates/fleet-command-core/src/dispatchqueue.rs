//! DispatchQueue: Rust port of fsm/FleetCommandFsm/DispatchQueue.lean.
//!
//! JSON encoding (see the Lean header): state {"queue": [item], "seen": [cid]}, item
//! {"cid", "prio", "target"}, targets "acme/web-app" | "acme/api-core" | "acme/data-pipe".
//! A refusal is a value (an effect), never an error and never a panic.

use crate::json::Json;
use crate::vectors::Machine;

#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Target {
    WebApp,
    ApiCore,
    DataPipe,
}

#[derive(Clone, Debug, PartialEq)]
pub struct Item {
    pub cid: i64,
    pub prio: i64,
    pub target: Target,
}

#[derive(Clone, Debug, PartialEq)]
pub struct State {
    pub queue: Vec<Item>,
    pub seen: Vec<i64>,
}

#[derive(Clone, Debug, PartialEq)]
pub enum Action {
    Dispatch { cid: i64, prio: i64, target: Target },
    SetPriority { cid: i64, prio: i64 },
    Cancel { cid: i64 },
}

#[derive(Clone, Debug, PartialEq)]
pub enum Effect {
    Accepted(i64),
    Duplicate(i64),
    Reprioritized(i64),
    Cancelled(i64),
    NotFound(i64),
}

/// Insert behind every item of priority at least as high.
pub fn ins(x: Item, queue: &Vec<Item>) -> Vec<Item> {
    let mut out: Vec<Item> = Vec::new();
    let mut placed = false;
    for y in queue.iter() {
        if !placed && y.prio < x.prio {
            out.push(x.clone());
            placed = true;
        }
        out.push(y.clone());
    }
    if !placed {
        out.push(x);
    }
    out
}

/// `a` comes before `b`: its priority is not lower.
pub fn before(a: &Item, b: &Item) -> bool {
    b.prio <= a.prio
}

fn without(queue: &Vec<Item>, cid: i64) -> Vec<Item> {
    queue.iter().cloned().filter(|i| i.cid != cid).collect()
}

fn find(queue: &Vec<Item>, cid: i64) -> Option<Item> {
    for i in queue.iter() {
        if i.cid == cid {
            return Some(i.clone());
        }
    }
    None
}

pub fn step(state: &State, action: &Action) -> (State, Vec<Effect>) {
    match action {
        Action::Dispatch { cid, prio, target } => {
            if state.seen.contains(cid) {
                return (state.clone(), vec![Effect::Duplicate(*cid)]);
            }
            let item = Item { cid: *cid, prio: *prio, target: *target };
            let mut seen: Vec<i64> = vec![*cid];
            seen.extend(state.seen.iter().cloned());
            (State { queue: ins(item, &state.queue), seen: seen }, vec![Effect::Accepted(*cid)])
        }
        Action::SetPriority { cid, prio } => match find(&state.queue, *cid) {
            None => (state.clone(), vec![Effect::NotFound(*cid)]),
            Some(old) => {
                let item = Item { cid: *cid, prio: *prio, target: old.target };
                (
                    State { queue: ins(item, &without(&state.queue, *cid)), seen: state.seen.clone() },
                    vec![Effect::Reprioritized(*cid)],
                )
            }
        },
        Action::Cancel { cid } => match find(&state.queue, *cid) {
            None => (state.clone(), vec![Effect::NotFound(*cid)]),
            Some(_) => (
                State { queue: without(&state.queue, *cid), seen: state.seen.clone() },
                vec![Effect::Cancelled(*cid)],
            ),
        },
    }
}

// ---- JSON encoding ----

fn target_to_str(t: Target) -> &'static str {
    match t {
        Target::WebApp => "acme/web-app",
        Target::ApiCore => "acme/api-core",
        Target::DataPipe => "acme/data-pipe",
    }
}

fn target_from_str(s: &str) -> Result<Target, String> {
    match s {
        "acme/web-app" => Ok(Target::WebApp),
        "acme/api-core" => Ok(Target::ApiCore),
        "acme/data-pipe" => Ok(Target::DataPipe),
        _ => Err(format!("unknown target: {}", s)),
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

fn item_from_json(j: &Json) -> Result<Item, String> {
    if j.as_obj().is_none() {
        return Err("item must be an object".to_string());
    }
    let target = target_from_str(&str_field(j, "target")?)?;
    Ok(Item { cid: int_field(j, "cid")?, prio: int_field(j, "prio")?, target: target })
}

fn item_to_json(i: &Item) -> Json {
    Json::obj(vec![
        ("cid", Json::Int(i.cid)),
        ("prio", Json::Int(i.prio)),
        ("target", Json::str(target_to_str(i.target))),
    ])
}

pub fn state_from_json(j: &Json) -> Result<State, String> {
    if j.as_obj().is_none() {
        return Err("state must be an object".to_string());
    }
    let queue_arr = match j.get("queue").and_then(|v| v.as_arr()) {
        Some(a) => a,
        None => return Err("queue must be an array".to_string()),
    };
    let mut queue: Vec<Item> = Vec::new();
    for x in queue_arr.iter() {
        queue.push(item_from_json(x)?);
    }
    let seen_arr = match j.get("seen").and_then(|v| v.as_arr()) {
        Some(a) => a,
        None => return Err("seen must be an array".to_string()),
    };
    let mut seen: Vec<i64> = Vec::new();
    for x in seen_arr.iter() {
        match x.as_i64() {
            Some(n) if n >= 0 => seen.push(n),
            _ => return Err("seen entries must be natural numbers".to_string()),
        }
    }
    Ok(State { queue: queue, seen: seen })
}

pub fn state_to_json(s: &State) -> Json {
    Json::obj(vec![
        ("queue", Json::arr(s.queue.iter().map(|i| item_to_json(i)).collect())),
        ("seen", Json::arr(s.seen.iter().map(|n| Json::Int(*n)).collect())),
    ])
}

pub fn action_from_json(j: &Json) -> Result<Action, String> {
    if j.as_obj().is_none() {
        return Err("action must be an object".to_string());
    }
    let kind = str_field(j, "kind")?;
    match kind.as_str() {
        "dispatch" => {
            let target = target_from_str(&str_field(j, "target")?)?;
            Ok(Action::Dispatch { cid: int_field(j, "cid")?, prio: int_field(j, "prio")?, target: target })
        }
        "setPriority" => Ok(Action::SetPriority { cid: int_field(j, "cid")?, prio: int_field(j, "prio")? }),
        "cancel" => Ok(Action::Cancel { cid: int_field(j, "cid")? }),
        _ => Err(format!("unknown action kind: {}", kind)),
    }
}

pub fn action_to_json(a: &Action) -> Json {
    match a {
        Action::Dispatch { cid, prio, target } => Json::obj(vec![
            ("cid", Json::Int(*cid)),
            ("kind", Json::str("dispatch")),
            ("prio", Json::Int(*prio)),
            ("target", Json::str(target_to_str(*target))),
        ]),
        Action::SetPriority { cid, prio } => Json::obj(vec![
            ("cid", Json::Int(*cid)),
            ("kind", Json::str("setPriority")),
            ("prio", Json::Int(*prio)),
        ]),
        Action::Cancel { cid } => Json::obj(vec![("cid", Json::Int(*cid)), ("kind", Json::str("cancel"))]),
    }
}

pub fn effect_to_json(e: &Effect) -> Json {
    let (kind, cid) = match e {
        Effect::Accepted(c) => ("accepted", *c),
        Effect::Duplicate(c) => ("duplicate", *c),
        Effect::Reprioritized(c) => ("reprioritized", *c),
        Effect::Cancelled(c) => ("cancelled", *c),
        Effect::NotFound(c) => ("notFound", *c),
    };
    Json::obj(vec![("cid", Json::Int(cid)), ("kind", Json::str(kind))])
}

pub fn effect_from_json(j: &Json) -> Result<Effect, String> {
    if j.as_obj().is_none() {
        return Err("effect must be an object".to_string());
    }
    let kind = str_field(j, "kind")?;
    let cid = int_field(j, "cid")?;
    match kind.as_str() {
        "accepted" => Ok(Effect::Accepted(cid)),
        "duplicate" => Ok(Effect::Duplicate(cid)),
        "reprioritized" => Ok(Effect::Reprioritized(cid)),
        "cancelled" => Ok(Effect::Cancelled(cid)),
        "notFound" => Ok(Effect::NotFound(cid)),
        _ => Err(format!("unknown effect kind: {}", kind)),
    }
}

pub struct DispatchQueueMachine;

impl Machine for DispatchQueueMachine {
    fn module(&self) -> &'static str {
        "DispatchQueue"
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

    fn it(cid: i64, prio: i64, target: Target) -> Item {
        Item { cid: cid, prio: prio, target: target }
    }

    fn sample() -> State {
        State {
            queue: vec![it(1, 5, Target::WebApp), it(2, 3, Target::ApiCore), it(3, 1, Target::DataPipe)],
            seen: vec![3, 2, 1],
        }
    }

    fn empty() -> State {
        State { queue: vec![], seen: vec![] }
    }

    fn sorted(q: &Vec<Item>) -> bool {
        for i in 1..q.len() {
            if !before(&q[i - 1], &q[i]) {
                return false;
            }
        }
        true
    }

    fn cids(q: &Vec<Item>) -> Vec<i64> {
        let mut v: Vec<i64> = q.iter().map(|i| i.cid).collect();
        v.sort();
        v
    }

    #[test]
    fn dispatch_idempotent_by_client_id() {
        let a = Action::Dispatch { cid: 9, prio: 4, target: Target::ApiCore };
        let (s1, _) = step(&sample(), &a);
        let (s2, eff) = step(&s1, &a);
        assert_eq!(s1, s2);
        assert_eq!(eff, vec![Effect::Duplicate(9)]);
        let (e1, _) = step(&empty(), &a);
        let (e2, _) = step(&e1, &a);
        assert_eq!(e1, e2);
    }

    #[test]
    fn double_submit_with_different_payload_is_still_a_duplicate() {
        let (s1, _) = step(&empty(), &Action::Dispatch { cid: 1, prio: 5, target: Target::WebApp });
        let (s2, eff) = step(&s1, &Action::Dispatch { cid: 1, prio: 9, target: Target::DataPipe });
        assert_eq!(s1, s2);
        assert_eq!(eff, vec![Effect::Duplicate(1)]);
    }

    #[test]
    fn no_silent_drop() {
        let actions = vec![
            Action::Dispatch { cid: 1, prio: 1, target: Target::WebApp },
            Action::Dispatch { cid: 8, prio: 1, target: Target::WebApp },
            Action::SetPriority { cid: 1, prio: 2 },
            Action::SetPriority { cid: 8, prio: 2 },
            Action::Cancel { cid: 1 },
            Action::Cancel { cid: 8 },
        ];
        for a in actions.iter() {
            assert!(!step(&sample(), a).1.is_empty());
            assert!(!step(&empty(), a).1.is_empty());
        }
    }

    #[test]
    fn priority_order_total() {
        let items = vec![it(1, 0, Target::WebApp), it(2, 3, Target::ApiCore), it(3, 3, Target::DataPipe)];
        for a in items.iter() {
            for b in items.iter() {
                assert!(before(a, b) || before(b, a));
            }
        }
    }

    #[test]
    fn queue_stays_sorted_and_set_is_preserved_by_reorder() {
        for p in 0..8 {
            for c in 1..4 {
                let (s, eff) = step(&sample(), &Action::SetPriority { cid: c, prio: p });
                assert_eq!(eff, vec![Effect::Reprioritized(c)]);
                assert!(sorted(&s.queue));
                assert_eq!(cids(&s.queue), vec![1, 2, 3]);
                assert_eq!(s.seen, sample().seen);
            }
        }
    }

    #[test]
    fn equal_priority_keeps_arrival_order() {
        let (s, _) = step(&sample(), &Action::Dispatch { cid: 4, prio: 5, target: Target::DataPipe });
        assert_eq!(cids(&s.queue), vec![1, 2, 3, 4]);
        assert_eq!(s.queue[1].cid, 4);
        let (s2, _) = step(&sample(), &Action::SetPriority { cid: 1, prio: 5 });
        assert_eq!(s2.queue[0].cid, 1);
    }

    #[test]
    fn reorder_keeps_the_target() {
        let (s, _) = step(&sample(), &Action::SetPriority { cid: 3, prio: 9 });
        assert_eq!(s.queue[0], it(3, 9, Target::DataPipe));
    }

    #[test]
    fn cancelled_id_is_still_a_duplicate() {
        let (s, eff) = step(&sample(), &Action::Cancel { cid: 2 });
        assert_eq!(eff, vec![Effect::Cancelled(2)]);
        assert_eq!(cids(&s.queue), vec![1, 3]);
        let (s2, eff2) = step(&s, &Action::Dispatch { cid: 2, prio: 3, target: Target::ApiCore });
        assert_eq!(s2, s);
        assert_eq!(eff2, vec![Effect::Duplicate(2)]);
    }

    #[test]
    fn unknown_ids_are_refused_as_values() {
        let (s, eff) = step(&sample(), &Action::Cancel { cid: 8 });
        assert_eq!(s, sample());
        assert_eq!(eff, vec![Effect::NotFound(8)]);
        let (s2, eff2) = step(&empty(), &Action::SetPriority { cid: 1, prio: 1 });
        assert_eq!(s2, empty());
        assert_eq!(eff2, vec![Effect::NotFound(1)]);
    }

    #[test]
    fn malformed_payload_fails_closed() {
        let bad_kind = Json::obj(vec![("kind", Json::str("pause")), ("cid", Json::Int(1))]);
        assert!(action_from_json(&bad_kind).is_err());
        let bad_target = Json::obj(vec![
            ("kind", Json::str("dispatch")),
            ("cid", Json::Int(1)),
            ("prio", Json::Int(1)),
            ("target", Json::str("acme/other")),
        ]);
        assert!(action_from_json(&bad_target).is_err());
        let negative = Json::obj(vec![("kind", Json::str("cancel")), ("cid", Json::Int(-1))]);
        assert!(action_from_json(&negative).is_err());
        assert!(action_from_json(&Json::str("cancel")).is_err());
        assert!(state_from_json(&Json::obj(vec![("queue", Json::arr(vec![]))])).is_err());
        assert!(state_from_json(&Json::arr(vec![])).is_err());
        assert!(effect_from_json(&Json::obj(vec![("kind", Json::str("x")), ("cid", Json::Int(1))])).is_err());
        assert!(DispatchQueueMachine.run(&state_to_json(&empty()), &bad_kind).is_err());
    }

    #[test]
    fn json_round_trip() {
        let s = sample();
        assert_eq!(state_from_json(&state_to_json(&s)), Ok(s));
        let a = Action::Dispatch { cid: 4, prio: 2, target: Target::WebApp };
        assert_eq!(action_from_json(&action_to_json(&a)), Ok(a));
        let e = Effect::NotFound(3);
        assert_eq!(effect_from_json(&effect_to_json(&e)), Ok(e));
    }
}
