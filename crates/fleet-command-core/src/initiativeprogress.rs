//! InitiativeProgress: Rust port of fsm/FleetCommandFsm/InitiativeProgress.lean.
//!
//! JSON encoding (see the Lean header): state {"blocked", "filled", "verified"}, action and
//! effect {"kind": <name>}. A refusal is a value (an effect), never an error and never a panic.

use crate::json::Json;
use crate::vectors::Machine;

#[derive(Clone, Debug, PartialEq)]
pub struct State {
    pub filled: i64,
    pub verified: i64,
    pub blocked: bool,
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Action {
    Verify,
    Advance,
    Retract,
    Block,
    Unblock,
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Effect {
    FactVerified,
    FactCapped,
    Advanced,
    RefusedUnverified,
    Retracted,
    RefusedNoFact,
    BlockedShown,
    Unblocked,
    RefusedNotBlocked,
}

/// The four segments of the bar, lit from the left.
pub fn bar(s: &State) -> Vec<bool> {
    let mut out = Vec::new();
    for i in 0..4 {
        out.push(i < s.filled);
    }
    out
}

pub fn step(state: &State, action: &Action) -> (State, Vec<Effect>) {
    let s = state.clone();
    match action {
        Action::Verify => {
            if s.verified < 4 {
                (State { filled: s.filled, verified: s.verified + 1, blocked: s.blocked }, vec![Effect::FactVerified])
            } else {
                (s, vec![Effect::FactCapped])
            }
        }
        Action::Advance => {
            if s.filled < s.verified {
                (State { filled: s.filled + 1, verified: s.verified, blocked: s.blocked }, vec![Effect::Advanced])
            } else {
                (s, vec![Effect::RefusedUnverified])
            }
        }
        Action::Retract => {
            if 0 < s.verified {
                let v = s.verified - 1;
                let f = if s.filled < v { s.filled } else { v };
                (State { filled: f, verified: v, blocked: s.blocked }, vec![Effect::Retracted])
            } else {
                (s, vec![Effect::RefusedNoFact])
            }
        }
        Action::Block => (State { filled: s.filled, verified: s.verified, blocked: true }, vec![Effect::BlockedShown]),
        Action::Unblock => {
            if s.blocked {
                (State { filled: s.filled, verified: s.verified, blocked: false }, vec![Effect::Unblocked])
            } else {
                (s, vec![Effect::RefusedNotBlocked])
            }
        }
    }
}

fn action_from_str(s: &str) -> Result<Action, String> {
    match s {
        "verify" => Ok(Action::Verify),
        "advance" => Ok(Action::Advance),
        "retract" => Ok(Action::Retract),
        "block" => Ok(Action::Block),
        "unblock" => Ok(Action::Unblock),
        _ => Err(format!("unknown action kind {}", s)),
    }
}

fn effect_to_str(e: &Effect) -> &'static str {
    match e {
        Effect::FactVerified => "factVerified",
        Effect::FactCapped => "factCapped",
        Effect::Advanced => "advanced",
        Effect::RefusedUnverified => "refusedUnverified",
        Effect::Retracted => "retracted",
        Effect::RefusedNoFact => "refusedNoFact",
        Effect::BlockedShown => "blockedShown",
        Effect::Unblocked => "unblocked",
        Effect::RefusedNotBlocked => "refusedNotBlocked",
    }
}

fn effect_from_str(s: &str) -> Result<Effect, String> {
    match s {
        "factVerified" => Ok(Effect::FactVerified),
        "factCapped" => Ok(Effect::FactCapped),
        "advanced" => Ok(Effect::Advanced),
        "refusedUnverified" => Ok(Effect::RefusedUnverified),
        "retracted" => Ok(Effect::Retracted),
        "refusedNoFact" => Ok(Effect::RefusedNoFact),
        "blockedShown" => Ok(Effect::BlockedShown),
        "unblocked" => Ok(Effect::Unblocked),
        "refusedNotBlocked" => Ok(Effect::RefusedNotBlocked),
        _ => Err(format!("unknown effect kind {}", s)),
    }
}

fn nat_field(j: &Json, key: &str) -> Result<i64, String> {
    match j.get(key).and_then(|x| x.as_i64()) {
        Some(n) => {
            if n < 0 {
                Err(format!("field {} is negative", key))
            } else {
                Ok(n)
            }
        }
        None => Err(format!("missing or non-integer field {}", key)),
    }
}

fn kind_field(j: &Json) -> Result<String, String> {
    match j.get("kind").and_then(|x| x.as_str()) {
        Some(k) => Ok(k.to_string()),
        None => Err("missing or non-string kind".to_string()),
    }
}

pub fn state_from_json(j: &Json) -> Result<State, String> {
    if j.as_obj().is_none() {
        return Err("state is not an object".to_string());
    }
    let blocked = match j.get("blocked").and_then(|x| x.as_bool()) {
        Some(b) => b,
        None => return Err("missing or non-bool field blocked".to_string()),
    };
    Ok(State {
        filled: nat_field(j, "filled")?,
        verified: nat_field(j, "verified")?,
        blocked,
    })
}

pub fn state_to_json(s: &State) -> Json {
    Json::obj(vec![
        ("blocked", Json::Bool(s.blocked)),
        ("filled", Json::Int(s.filled)),
        ("verified", Json::Int(s.verified)),
    ])
}

pub fn action_from_json(j: &Json) -> Result<Action, String> {
    if j.as_obj().is_none() {
        return Err("action is not an object".to_string());
    }
    let k = kind_field(j)?;
    action_from_str(&k)
}

pub fn effect_from_json(j: &Json) -> Result<Effect, String> {
    if j.as_obj().is_none() {
        return Err("effect is not an object".to_string());
    }
    let k = kind_field(j)?;
    effect_from_str(&k)
}

pub fn effect_to_json(e: &Effect) -> Json {
    Json::obj(vec![("kind", Json::str(effect_to_str(e)))])
}

pub struct InitiativeProgressMachine;

impl Machine for InitiativeProgressMachine {
    fn module(&self) -> &'static str {
        "InitiativeProgress"
    }

    fn run(&self, initial: &Json, action: &Json) -> Result<(Json, Vec<Json>), String> {
        let s = state_from_json(initial)?;
        let a = action_from_json(action)?;
        let (next, effects) = step(&s, &a);
        let mut out = Vec::new();
        for e in effects.iter() {
            out.push(effect_to_json(e));
        }
        Ok((state_to_json(&next), out))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn st(filled: i64, verified: i64, blocked: bool) -> State {
        State { filled, verified, blocked }
    }

    fn all_actions() -> Vec<Action> {
        vec![Action::Verify, Action::Advance, Action::Retract, Action::Block, Action::Unblock]
    }

    fn valid_states() -> Vec<State> {
        let mut out = Vec::new();
        for v in 0..5 {
            for f in 0..(v + 1) {
                out.push(st(f, v, false));
                out.push(st(f, v, true));
            }
        }
        out
    }

    #[test]
    fn progress_never_exceeds_verified_facts() {
        for s in valid_states().iter() {
            for a in all_actions().iter() {
                let (n, _) = step(s, a);
                assert!(n.filled <= n.verified, "{:?} {:?}", s, a);
            }
        }
    }

    #[test]
    fn no_silent_block() {
        for s in valid_states().iter() {
            let (n, e) = step(s, &Action::Block);
            assert!(n.blocked);
            assert_eq!(e, vec![Effect::BlockedShown]);
            assert_eq!(n.filled, s.filled);
        }
    }

    #[test]
    fn progress_bounds_exact() {
        for s in valid_states().iter() {
            assert_eq!(bar(s).len(), 4);
            for a in all_actions().iter() {
                let (n, _) = step(s, a);
                assert!(n.filled <= n.verified && n.verified <= 4);
            }
        }
        assert_eq!(bar(&st(2, 3, false)), vec![true, true, false, false]);
    }

    #[test]
    fn advance_without_fact_is_a_refusal_value() {
        let (n, e) = step(&st(2, 2, false), &Action::Advance);
        assert_eq!(n, st(2, 2, false));
        assert_eq!(e, vec![Effect::RefusedUnverified]);
    }

    #[test]
    fn retract_clamps_filled() {
        let (n, e) = step(&st(3, 3, false), &Action::Retract);
        assert_eq!(n, st(2, 2, false));
        assert_eq!(e, vec![Effect::Retracted]);
        let (n2, e2) = step(&st(0, 0, false), &Action::Retract);
        assert_eq!(n2, st(0, 0, false));
        assert_eq!(e2, vec![Effect::RefusedNoFact]);
    }

    #[test]
    fn verify_caps_at_four_and_double_block_is_idempotent() {
        let (n, e) = step(&st(4, 4, false), &Action::Verify);
        assert_eq!(n, st(4, 4, false));
        assert_eq!(e, vec![Effect::FactCapped]);
        let (b1, _) = step(&st(1, 2, false), &Action::Block);
        let (b2, e2) = step(&b1, &Action::Block);
        assert_eq!(b1, b2);
        assert_eq!(e2, vec![Effect::BlockedShown]);
    }

    #[test]
    fn unblock_of_unblocked_is_refused() {
        let (n, e) = step(&st(1, 1, false), &Action::Unblock);
        assert_eq!(n, st(1, 1, false));
        assert_eq!(e, vec![Effect::RefusedNotBlocked]);
    }

    #[test]
    fn malformed_payloads_fail_closed() {
        let bad_action = Json::obj(vec![("kind", Json::str("explode"))]);
        let good_state = state_to_json(&st(0, 0, false));
        assert!(InitiativeProgressMachine.run(&good_state, &bad_action).is_err());
        assert!(action_from_json(&Json::Null).is_err());
        assert!(action_from_json(&Json::obj(vec![("kind", Json::Int(1))])).is_err());
        assert!(state_from_json(&Json::obj(vec![("filled", Json::Int(0))])).is_err());
        let neg = Json::obj(vec![
            ("blocked", Json::Bool(false)),
            ("filled", Json::Int(-1)),
            ("verified", Json::Int(0)),
        ]);
        assert!(state_from_json(&neg).is_err());
        assert!(effect_from_json(&Json::obj(vec![("kind", Json::str("nope"))])).is_err());
    }

    #[test]
    fn json_roundtrip() {
        let s = st(2, 3, true);
        assert_eq!(state_from_json(&state_to_json(&s)).unwrap(), s);
        let e = Effect::RefusedNotBlocked;
        assert_eq!(effect_from_json(&effect_to_json(&e)).unwrap(), e);
    }
}
