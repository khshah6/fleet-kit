//! DecisionCustody: Rust port of fsm/FleetCommandFsm/DecisionCustody.lean.
//!
//! JSON encoding (see the Lean header): tier "cos" | "caretaker" | "worker"; exception null or
//! {"submitted", "topic", "ver"}; state {"caretaker", "cos", "orders", "worker"} (orders newest
//! first); action {"kind": "raise"|"submit"|"preventRepeat", ...}; effect {"kind", "tier"}.
//! A refusal is a value (an effect that leaves the state unchanged), never a panic.

use crate::json::Json;
use crate::vectors::Machine;

#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Tier {
    Cos,
    Caretaker,
    Worker,
}

#[derive(Clone, Debug, PartialEq)]
pub struct Exc {
    pub topic: i64,
    pub ver: i64,
    pub submitted: bool,
}

#[derive(Clone, Debug, PartialEq)]
pub struct Order {
    pub tier: Tier,
    pub topic: i64,
}

#[derive(Clone, Debug, PartialEq)]
pub struct State {
    pub cos: Option<Exc>,
    pub caretaker: Option<Exc>,
    pub worker: Option<Exc>,
    pub orders: Vec<Order>,
}

#[derive(Clone, Debug, PartialEq)]
pub enum Action {
    Raise(Tier, i64),
    Submit(Tier, i64),
    PreventRepeat(Tier),
}

#[derive(Clone, Debug, PartialEq)]
pub enum Effect {
    Raised(Tier),
    Suppressed(Tier),
    Occupied(Tier),
    Submitted(Tier),
    AlreadySubmitted(Tier),
    Stale(Tier),
    NotFound(Tier),
    NotSubmitted(Tier),
    AlreadyCodified(Tier),
    Codified(Tier),
}

fn action_tier(a: &Action) -> Tier {
    match a {
        Action::Raise(t, _) => *t,
        Action::Submit(t, _) => *t,
        Action::PreventRepeat(t) => *t,
    }
}

pub fn get_slot(s: &State, t: Tier) -> Option<Exc> {
    match t {
        Tier::Cos => s.cos.clone(),
        Tier::Caretaker => s.caretaker.clone(),
        Tier::Worker => s.worker.clone(),
    }
}

fn set_slot(s: &State, t: Tier, e: Option<Exc>) -> State {
    let mut n = s.clone();
    match t {
        Tier::Cos => n.cos = e,
        Tier::Caretaker => n.caretaker = e,
        Tier::Worker => n.worker = e,
    }
    n
}

fn has_order(os: &Vec<Order>, t: Tier, topic: i64) -> bool {
    os.iter().any(|o| o.tier == t && o.topic == topic)
}

/// The new slot, the new orders and the effect of an action.
fn react(s: &State, a: &Action) -> (Option<Exc>, Vec<Order>, Effect) {
    match a {
        Action::Raise(t, topic) => {
            if has_order(&s.orders, *t, *topic) {
                return (get_slot(s, *t), s.orders.clone(), Effect::Suppressed(*t));
            }
            match get_slot(s, *t) {
                None => (
                    Some(Exc { topic: *topic, ver: 0, submitted: false }),
                    s.orders.clone(),
                    Effect::Raised(*t),
                ),
                Some(x) => (Some(x), s.orders.clone(), Effect::Occupied(*t)),
            }
        }
        Action::Submit(t, v) => match get_slot(s, *t) {
            None => (None, s.orders.clone(), Effect::NotFound(*t)),
            Some(x) => {
                if x.submitted {
                    (Some(x), s.orders.clone(), Effect::AlreadySubmitted(*t))
                } else if x.ver == *v {
                    let n = Exc { topic: x.topic, ver: x.ver + 1, submitted: true };
                    (Some(n), s.orders.clone(), Effect::Submitted(*t))
                } else {
                    (Some(x), s.orders.clone(), Effect::Stale(*t))
                }
            }
        },
        Action::PreventRepeat(t) => match get_slot(s, *t) {
            None => (None, s.orders.clone(), Effect::NotFound(*t)),
            Some(x) => {
                if x.submitted {
                    if has_order(&s.orders, *t, x.topic) {
                        (Some(x), s.orders.clone(), Effect::AlreadyCodified(*t))
                    } else {
                        let mut os: Vec<Order> = vec![Order { tier: *t, topic: x.topic }];
                        for o in s.orders.iter() {
                            os.push(o.clone());
                        }
                        (Some(x), os, Effect::Codified(*t))
                    }
                } else {
                    (Some(x), s.orders.clone(), Effect::NotSubmitted(*t))
                }
            }
        },
    }
}

pub fn step(state: &State, action: &Action) -> (State, Vec<Effect>) {
    let (slot, orders, effect) = react(state, action);
    let mut n = set_slot(state, action_tier(action), slot);
    n.orders = orders;
    (n, vec![effect])
}

// ---- JSON encoding ----

fn tier_to_str(t: Tier) -> &'static str {
    match t {
        Tier::Cos => "cos",
        Tier::Caretaker => "caretaker",
        Tier::Worker => "worker",
    }
}

fn tier_from_json(j: Option<&Json>) -> Result<Tier, String> {
    match j {
        Some(v) => match v.as_str() {
            Some("cos") => Ok(Tier::Cos),
            Some("caretaker") => Ok(Tier::Caretaker),
            Some("worker") => Ok(Tier::Worker),
            Some(other) => Err(format!("unknown tier: {}", other)),
            None => Err("tier must be a string".to_string()),
        },
        None => Err("missing field tier".to_string()),
    }
}

fn nat_field(j: &Json, key: &str) -> Result<i64, String> {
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

fn kind_of(j: &Json) -> Result<String, String> {
    if j.as_obj().is_none() {
        return Err("expected an object".to_string());
    }
    match j.get("kind") {
        Some(v) => match v.as_str() {
            Some(s) => Ok(s.to_string()),
            None => Err("field kind must be a string".to_string()),
        },
        None => Err("missing field kind".to_string()),
    }
}

fn exc_from_json(j: Option<&Json>) -> Result<Option<Exc>, String> {
    match j {
        None => Err("missing slot".to_string()),
        Some(Json::Null) => Ok(None),
        Some(v) => {
            if v.as_obj().is_none() {
                return Err("exception must be null or an object".to_string());
            }
            let submitted = match v.get("submitted") {
                Some(b) => match b.as_bool() {
                    Some(x) => x,
                    None => return Err("field submitted must be a boolean".to_string()),
                },
                None => return Err("missing field submitted".to_string()),
            };
            Ok(Some(Exc { topic: nat_field(v, "topic")?, ver: nat_field(v, "ver")?, submitted: submitted }))
        }
    }
}

fn exc_to_json(e: &Option<Exc>) -> Json {
    match e {
        None => Json::Null,
        Some(x) => Json::obj(vec![
            ("submitted", Json::Bool(x.submitted)),
            ("topic", Json::Int(x.topic)),
            ("ver", Json::Int(x.ver)),
        ]),
    }
}

pub fn state_from_json(j: &Json) -> Result<State, String> {
    if j.as_obj().is_none() {
        return Err("state must be an object".to_string());
    }
    let cos = exc_from_json(j.get("cos"))?;
    let caretaker = exc_from_json(j.get("caretaker"))?;
    let worker = exc_from_json(j.get("worker"))?;
    let arr = match j.get("orders") {
        Some(v) => match v.as_arr() {
            Some(a) => a,
            None => return Err("orders must be an array".to_string()),
        },
        None => return Err("missing field orders".to_string()),
    };
    let mut orders: Vec<Order> = Vec::new();
    for o in arr.iter() {
        if o.as_obj().is_none() {
            return Err("order must be an object".to_string());
        }
        orders.push(Order { tier: tier_from_json(o.get("tier"))?, topic: nat_field(o, "topic")? });
    }
    Ok(State { cos: cos, caretaker: caretaker, worker: worker, orders: orders })
}

pub fn state_to_json(s: &State) -> Json {
    Json::obj(vec![
        ("caretaker", exc_to_json(&s.caretaker)),
        ("cos", exc_to_json(&s.cos)),
        (
            "orders",
            Json::arr(
                s.orders
                    .iter()
                    .map(|o| {
                        Json::obj(vec![
                            ("tier", Json::str(tier_to_str(o.tier))),
                            ("topic", Json::Int(o.topic)),
                        ])
                    })
                    .collect(),
            ),
        ),
        ("worker", exc_to_json(&s.worker)),
    ])
}

pub fn action_from_json(j: &Json) -> Result<Action, String> {
    let kind = kind_of(j)?;
    let tier = tier_from_json(j.get("tier"))?;
    match kind.as_str() {
        "raise" => Ok(Action::Raise(tier, nat_field(j, "topic")?)),
        "submit" => Ok(Action::Submit(tier, nat_field(j, "ver")?)),
        "preventRepeat" => Ok(Action::PreventRepeat(tier)),
        _ => Err(format!("unknown action kind: {}", kind)),
    }
}

pub fn action_to_json(a: &Action) -> Json {
    match a {
        Action::Raise(t, topic) => Json::obj(vec![
            ("kind", Json::str("raise")),
            ("tier", Json::str(tier_to_str(*t))),
            ("topic", Json::Int(*topic)),
        ]),
        Action::Submit(t, ver) => Json::obj(vec![
            ("kind", Json::str("submit")),
            ("tier", Json::str(tier_to_str(*t))),
            ("ver", Json::Int(*ver)),
        ]),
        Action::PreventRepeat(t) => Json::obj(vec![
            ("kind", Json::str("preventRepeat")),
            ("tier", Json::str(tier_to_str(*t))),
        ]),
    }
}

pub fn effect_to_json(e: &Effect) -> Json {
    let (kind, t) = match e {
        Effect::Raised(t) => ("raised", *t),
        Effect::Suppressed(t) => ("suppressed", *t),
        Effect::Occupied(t) => ("occupied", *t),
        Effect::Submitted(t) => ("submitted", *t),
        Effect::AlreadySubmitted(t) => ("alreadySubmitted", *t),
        Effect::Stale(t) => ("stale", *t),
        Effect::NotFound(t) => ("notFound", *t),
        Effect::NotSubmitted(t) => ("notSubmitted", *t),
        Effect::AlreadyCodified(t) => ("alreadyCodified", *t),
        Effect::Codified(t) => ("codified", *t),
    };
    Json::obj(vec![("kind", Json::str(kind)), ("tier", Json::str(tier_to_str(t)))])
}

pub fn effect_from_json(j: &Json) -> Result<Effect, String> {
    let kind = kind_of(j)?;
    let t = tier_from_json(j.get("tier"))?;
    match kind.as_str() {
        "raised" => Ok(Effect::Raised(t)),
        "suppressed" => Ok(Effect::Suppressed(t)),
        "occupied" => Ok(Effect::Occupied(t)),
        "submitted" => Ok(Effect::Submitted(t)),
        "alreadySubmitted" => Ok(Effect::AlreadySubmitted(t)),
        "stale" => Ok(Effect::Stale(t)),
        "notFound" => Ok(Effect::NotFound(t)),
        "notSubmitted" => Ok(Effect::NotSubmitted(t)),
        "alreadyCodified" => Ok(Effect::AlreadyCodified(t)),
        "codified" => Ok(Effect::Codified(t)),
        _ => Err(format!("unknown effect kind: {}", kind)),
    }
}

pub struct DecisionCustodyMachine;

impl Machine for DecisionCustodyMachine {
    fn module(&self) -> &'static str {
        "DecisionCustody"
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

    fn empty() -> State {
        State { cos: None, caretaker: None, worker: None, orders: vec![] }
    }

    fn exc(topic: i64, ver: i64, submitted: bool) -> Option<Exc> {
        Some(Exc { topic: topic, ver: ver, submitted: submitted })
    }

    fn all_actions() -> Vec<Action> {
        vec![
            Action::Raise(Tier::Cos, 1),
            Action::Submit(Tier::Cos, 0),
            Action::PreventRepeat(Tier::Cos),
            Action::Raise(Tier::Worker, 3),
            Action::Submit(Tier::Caretaker, 2),
        ]
    }

    // no_double_submit (and idempotent dispatch on double submit)
    #[test]
    fn no_double_submit() {
        let mut s = empty();
        s.cos = exc(1, 0, false);
        let (s1, f1) = step(&s, &Action::Submit(Tier::Cos, 0));
        assert_eq!(f1, vec![Effect::Submitted(Tier::Cos)]);
        for v in 0..4 {
            let (s2, f2) = step(&s1, &Action::Submit(Tier::Cos, v));
            assert_eq!(f2, vec![Effect::AlreadySubmitted(Tier::Cos)]);
            assert_eq!(s2, s1);
        }
    }

    // stale_version_fences_commit (ETag conflict, then retry with the current version)
    #[test]
    fn stale_version_fences_commit_and_retry_succeeds() {
        let mut s = empty();
        s.cos = exc(1, 1, false);
        let (s1, f1) = step(&s, &Action::Submit(Tier::Cos, 0));
        assert_eq!(f1, vec![Effect::Stale(Tier::Cos)]);
        assert_eq!(s1, s);
        let (s2, f2) = step(&s1, &Action::Submit(Tier::Cos, 1));
        assert_eq!(f2, vec![Effect::Submitted(Tier::Cos)]);
        assert_eq!(s2.cos, exc(1, 2, true));
    }

    // tier_isolation
    #[test]
    fn tier_isolation() {
        let mut s = empty();
        s.cos = exc(1, 1, true);
        s.caretaker = exc(2, 0, false);
        s.worker = exc(3, 4, true);
        let tiers = vec![Tier::Cos, Tier::Caretaker, Tier::Worker];
        for a in all_actions().iter() {
            let (n, _) = step(&s, a);
            for u in tiers.iter() {
                if *u != action_tier(a) {
                    assert_eq!(get_slot(&n, *u), get_slot(&s, *u));
                }
            }
        }
    }

    // prevent_repeat_records_standing_order
    #[test]
    fn prevent_repeat_records_order_and_suppresses_raise() {
        let mut s = empty();
        s.worker = exc(3, 1, true);
        let (s1, f1) = step(&s, &Action::PreventRepeat(Tier::Worker));
        assert_eq!(f1, vec![Effect::Codified(Tier::Worker)]);
        assert_eq!(s1.orders, vec![Order { tier: Tier::Worker, topic: 3 }]);
        let mut s2 = s1.clone();
        s2.worker = None;
        let (s3, f3) = step(&s2, &Action::Raise(Tier::Worker, 3));
        assert_eq!(f3, vec![Effect::Suppressed(Tier::Worker)]);
        assert_eq!(s3, s2);
        let (_, f4) = step(&s2, &Action::Raise(Tier::Cos, 3));
        assert_eq!(f4, vec![Effect::Raised(Tier::Cos)]);
        let (_, f5) = step(&s1, &Action::PreventRepeat(Tier::Worker));
        assert_eq!(f5, vec![Effect::AlreadyCodified(Tier::Worker)]);
    }

    // a refusal leaves the whole state unchanged
    #[test]
    fn refusals_leave_state_unchanged() {
        let mut s = empty();
        s.cos = exc(1, 0, false);
        let refusals = vec![
            (Action::Raise(Tier::Cos, 4), Effect::Occupied(Tier::Cos)),
            (Action::Submit(Tier::Worker, 0), Effect::NotFound(Tier::Worker)),
            (Action::PreventRepeat(Tier::Cos), Effect::NotSubmitted(Tier::Cos)),
            (Action::PreventRepeat(Tier::Caretaker), Effect::NotFound(Tier::Caretaker)),
            (Action::Submit(Tier::Cos, 9), Effect::Stale(Tier::Cos)),
        ];
        for (a, e) in refusals.iter() {
            let (n, f) = step(&s, a);
            assert_eq!(n, s);
            assert_eq!(f, vec![e.clone()]);
        }
    }

    // Discovery is read-only: a state-less refusal never creates an exception
    #[test]
    fn suppressed_raise_creates_nothing() {
        let mut s = empty();
        s.orders = vec![Order { tier: Tier::Cos, topic: 1 }];
        let (n, f) = step(&s, &Action::Raise(Tier::Cos, 1));
        assert_eq!(n, s);
        assert_eq!(f, vec![Effect::Suppressed(Tier::Cos)]);
    }

    // malformed / stale payloads fail closed
    #[test]
    fn malformed_payloads_are_errors() {
        let m = DecisionCustodyMachine;
        let good = state_to_json(&empty());
        let bad_action = Json::obj(vec![("kind", Json::str("explode")), ("tier", Json::str("cos"))]);
        assert!(m.run(&good, &bad_action).is_err());
        let bad_tier = Json::obj(vec![("kind", Json::str("preventRepeat")), ("tier", Json::str("boss"))]);
        assert!(m.run(&good, &bad_tier).is_err());
        let neg = Json::obj(vec![
            ("kind", Json::str("submit")),
            ("tier", Json::str("cos")),
            ("ver", Json::Int(-1)),
        ]);
        assert!(m.run(&good, &neg).is_err());
        let act = action_to_json(&Action::PreventRepeat(Tier::Cos));
        assert!(m.run(&Json::Null, &act).is_err());
        assert!(m.run(&Json::obj(vec![("cos", Json::Null)]), &act).is_err());
        assert!(effect_from_json(&Json::str("x")).is_err());
    }

    #[test]
    fn json_round_trips() {
        let mut s = empty();
        s.cos = exc(1, 2, true);
        s.orders = vec![Order { tier: Tier::Worker, topic: 2 }];
        assert_eq!(state_from_json(&state_to_json(&s)), Ok(s));
        for a in all_actions().iter() {
            assert_eq!(action_from_json(&action_to_json(a)), Ok(a.clone()));
        }
        let e = Effect::AlreadyCodified(Tier::Caretaker);
        assert_eq!(effect_from_json(&effect_to_json(&e)), Ok(e));
    }
}
