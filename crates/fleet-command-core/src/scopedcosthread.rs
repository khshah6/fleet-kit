//! ScopedCosThread: plain CoS draft steering and multi-draft isolation.
//! Port of fsm/FleetCommandFsm/ScopedCosThread.lean (the Lean file is the source).

use crate::json::Json;
use crate::vectors::Machine;

#[derive(Debug, Clone, PartialEq)]
pub struct Draft {
    pub id: i64,
    pub entity: i64,
    pub rev: i64,
    pub launched: bool,
}

#[derive(Debug, Clone, PartialEq)]
pub struct State {
    pub drafts: Vec<Draft>,
}

#[derive(Debug, Clone, PartialEq)]
pub enum Refusal {
    DuplicateDraft,
    UnknownDraft,
    AlreadyLaunched,
    ThreadBound,
}

#[derive(Debug, Clone, PartialEq)]
pub enum Action {
    OpenDraft { id: i64, entity: i64 },
    EditDraft { id: i64 },
    OwnerApprove { id: i64 },
    Retarget { id: i64, entity: i64 },
}

#[derive(Debug, Clone, PartialEq)]
pub enum Effect {
    Opened { id: i64, entity: i64 },
    Edited { id: i64 },
    Launched { id: i64 },
    Refused(Refusal),
}

fn find_draft(s: &State, id: i64) -> Option<&Draft> {
    s.drafts.iter().find(|d| d.id == id)
}

fn map_draft(s: &State, id: i64, edit: bool) -> State {
    let mut out: Vec<Draft> = Vec::new();
    for d in s.drafts.iter() {
        let mut n = d.clone();
        if d.id == id {
            if edit {
                n.rev = d.rev + 1;
            } else {
                n.launched = true;
            }
        }
        out.push(n);
    }
    State { drafts: out }
}

fn refuse(s: &State, r: Refusal) -> (State, Vec<Effect>) {
    (s.clone(), vec![Effect::Refused(r)])
}

pub fn step(state: &State, action: &Action) -> (State, Vec<Effect>) {
    match action {
        Action::OpenDraft { id, entity } => {
            if find_draft(state, *id).is_some() {
                return refuse(state, Refusal::DuplicateDraft);
            }
            let mut drafts = state.drafts.clone();
            drafts.push(Draft { id: *id, entity: *entity, rev: 0, launched: false });
            (State { drafts: drafts }, vec![Effect::Opened { id: *id, entity: *entity }])
        }
        Action::EditDraft { id } => match find_draft(state, *id) {
            None => refuse(state, Refusal::UnknownDraft),
            Some(d) => {
                if d.launched {
                    refuse(state, Refusal::AlreadyLaunched)
                } else {
                    (map_draft(state, *id, true), vec![Effect::Edited { id: *id }])
                }
            }
        },
        Action::OwnerApprove { id } => match find_draft(state, *id) {
            None => refuse(state, Refusal::UnknownDraft),
            Some(d) => {
                if d.launched {
                    refuse(state, Refusal::AlreadyLaunched)
                } else {
                    (map_draft(state, *id, false), vec![Effect::Launched { id: *id }])
                }
            }
        },
        Action::Retarget { id, .. } => match find_draft(state, *id) {
            None => refuse(state, Refusal::UnknownDraft),
            Some(_) => refuse(state, Refusal::ThreadBound),
        },
    }
}

fn get_int(j: &Json, key: &str) -> Result<i64, String> {
    match j.get(key) {
        Some(v) => match v.as_i64() {
            Some(n) => Ok(n),
            None => Err(format!("field {} is not an integer", key)),
        },
        None => Err(format!("missing field {}", key)),
    }
}

fn get_str<'a>(j: &'a Json, key: &str) -> Result<&'a str, String> {
    match j.get(key) {
        Some(v) => match v.as_str() {
            Some(s) => Ok(s),
            None => Err(format!("field {} is not a string", key)),
        },
        None => Err(format!("missing field {}", key)),
    }
}

impl Refusal {
    pub fn from_name(s: &str) -> Result<Refusal, String> {
        match s {
            "duplicateDraft" => Ok(Refusal::DuplicateDraft),
            "unknownDraft" => Ok(Refusal::UnknownDraft),
            "alreadyLaunched" => Ok(Refusal::AlreadyLaunched),
            "threadBound" => Ok(Refusal::ThreadBound),
            _ => Err(format!("unknown refusal {}", s)),
        }
    }
    pub fn name(&self) -> &'static str {
        match self {
            Refusal::DuplicateDraft => "duplicateDraft",
            Refusal::UnknownDraft => "unknownDraft",
            Refusal::AlreadyLaunched => "alreadyLaunched",
            Refusal::ThreadBound => "threadBound",
        }
    }
}

impl State {
    pub fn from_json(j: &Json) -> Result<State, String> {
        let arr = match j.get("drafts") {
            Some(v) => match v.as_arr() {
                Some(a) => a,
                None => return Err("drafts is not an array".to_string()),
            },
            None => return Err("missing field drafts".to_string()),
        };
        let mut drafts: Vec<Draft> = Vec::new();
        for d in arr.iter() {
            let launched = match d.get("launched") {
                Some(v) => match v.as_bool() {
                    Some(b) => b,
                    None => return Err("launched is not a bool".to_string()),
                },
                None => return Err("missing field launched".to_string()),
            };
            drafts.push(Draft {
                id: get_int(d, "id")?,
                entity: get_int(d, "entity")?,
                rev: get_int(d, "rev")?,
                launched: launched,
            });
        }
        Ok(State { drafts: drafts })
    }

    pub fn to_json(&self) -> Json {
        let mut items: Vec<Json> = Vec::new();
        for d in self.drafts.iter() {
            items.push(Json::obj(vec![
                ("entity", Json::Int(d.entity)),
                ("id", Json::Int(d.id)),
                ("launched", Json::Bool(d.launched)),
                ("rev", Json::Int(d.rev)),
            ]));
        }
        Json::obj(vec![("drafts", Json::arr(items))])
    }
}

impl Action {
    pub fn from_json(j: &Json) -> Result<Action, String> {
        let kind = get_str(j, "kind")?;
        match kind {
            "openDraft" => Ok(Action::OpenDraft { id: get_int(j, "id")?, entity: get_int(j, "entity")? }),
            "editDraft" => Ok(Action::EditDraft { id: get_int(j, "id")? }),
            "ownerApprove" => Ok(Action::OwnerApprove { id: get_int(j, "id")? }),
            "retarget" => Ok(Action::Retarget { id: get_int(j, "id")?, entity: get_int(j, "entity")? }),
            _ => Err(format!("unknown action kind {}", kind)),
        }
    }

    pub fn to_json(&self) -> Json {
        match self {
            Action::OpenDraft { id, entity } => Json::obj(vec![
                ("entity", Json::Int(*entity)),
                ("id", Json::Int(*id)),
                ("kind", Json::str("openDraft")),
            ]),
            Action::EditDraft { id } => Json::obj(vec![("id", Json::Int(*id)), ("kind", Json::str("editDraft"))]),
            Action::OwnerApprove { id } => Json::obj(vec![("id", Json::Int(*id)), ("kind", Json::str("ownerApprove"))]),
            Action::Retarget { id, entity } => Json::obj(vec![
                ("entity", Json::Int(*entity)),
                ("id", Json::Int(*id)),
                ("kind", Json::str("retarget")),
            ]),
        }
    }
}

impl Effect {
    pub fn from_json(j: &Json) -> Result<Effect, String> {
        let kind = get_str(j, "effect")?;
        match kind {
            "opened" => Ok(Effect::Opened { id: get_int(j, "id")?, entity: get_int(j, "entity")? }),
            "edited" => Ok(Effect::Edited { id: get_int(j, "id")? }),
            "launched" => Ok(Effect::Launched { id: get_int(j, "id")? }),
            "refused" => Ok(Effect::Refused(Refusal::from_name(get_str(j, "reason")?)?)),
            _ => Err(format!("unknown effect {}", kind)),
        }
    }

    pub fn to_json(&self) -> Json {
        match self {
            Effect::Opened { id, entity } => Json::obj(vec![
                ("effect", Json::str("opened")),
                ("entity", Json::Int(*entity)),
                ("id", Json::Int(*id)),
            ]),
            Effect::Edited { id } => Json::obj(vec![("effect", Json::str("edited")), ("id", Json::Int(*id))]),
            Effect::Launched { id } => Json::obj(vec![("effect", Json::str("launched")), ("id", Json::Int(*id))]),
            Effect::Refused(r) => Json::obj(vec![("effect", Json::str("refused")), ("reason", Json::str(r.name()))]),
        }
    }
}

pub struct ScopedCosThreadMachine;

impl Machine for ScopedCosThreadMachine {
    fn module(&self) -> &'static str {
        "ScopedCosThread"
    }

    fn run(&self, initial: &Json, action: &Json) -> Result<(Json, Vec<Json>), String> {
        let state = State::from_json(initial)?;
        let act = Action::from_json(action)?;
        let (next, effects) = step(&state, &act);
        let mut out: Vec<Json> = Vec::new();
        for e in effects.iter() {
            out.push(e.to_json());
        }
        Ok((next.to_json(), out))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn d(id: i64, entity: i64, rev: i64, launched: bool) -> Draft {
        Draft { id: id, entity: entity, rev: rev, launched: launched }
    }

    fn st(v: Vec<Draft>) -> State {
        State { drafts: v }
    }

    #[test]
    fn thread_bound_to_single_entity() {
        let s = st(vec![d(1, 10, 2, false), d(2, 20, 1, true)]);
        for id in [1, 2, 9].iter() {
            let (n, _) = step(&s, &Action::Retarget { id: *id, entity: 99 });
            assert_eq!(n, s);
        }
        let (_, e) = step(&s, &Action::Retarget { id: 1, entity: 20 });
        assert_eq!(e, vec![Effect::Refused(Refusal::ThreadBound)]);
    }

    #[test]
    fn draft_edit_never_launches_without_owner_approve() {
        let s = st(vec![d(1, 10, 0, false), d(2, 20, 0, true)]);
        for id in [1, 2, 3].iter() {
            let (n, e) = step(&s, &Action::EditDraft { id: *id });
            for x in e.iter() {
                assert!(*x != Effect::Launched { id: *id });
            }
            for (a, b) in s.drafts.iter().zip(n.drafts.iter()) {
                assert_eq!(a.launched, b.launched);
            }
        }
    }

    #[test]
    fn multiple_drafts_isolated() {
        let s = st(vec![d(1, 10, 0, false), d(2, 20, 0, false), d(3, 30, 0, false)]);
        let (n, _) = step(&s, &Action::EditDraft { id: 2 });
        assert_eq!(n.drafts[0], s.drafts[0]);
        assert_eq!(n.drafts[2], s.drafts[2]);
        assert_eq!(n.drafts[1].rev, 1);
        let (m, _) = step(&s, &Action::OwnerApprove { id: 1 });
        assert_eq!(m.drafts[1], s.drafts[1]);
        assert!(m.drafts[0].launched);
    }

    #[test]
    fn double_open_and_double_approve_fail_closed() {
        let s = st(vec![d(1, 10, 0, false)]);
        let (n, e) = step(&s, &Action::OpenDraft { id: 1, entity: 11 });
        assert_eq!(n, s);
        assert_eq!(e, vec![Effect::Refused(Refusal::DuplicateDraft)]);
        let (a, _) = step(&s, &Action::OwnerApprove { id: 1 });
        let (b, e2) = step(&a, &Action::OwnerApprove { id: 1 });
        assert_eq!(a, b);
        assert_eq!(e2, vec![Effect::Refused(Refusal::AlreadyLaunched)]);
        let (c, e3) = step(&a, &Action::EditDraft { id: 1 });
        assert_eq!(c, a);
        assert_eq!(e3, vec![Effect::Refused(Refusal::AlreadyLaunched)]);
    }

    #[test]
    fn malformed_payload_is_an_error_not_a_panic() {
        let m = ScopedCosThreadMachine;
        let good = Json::obj(vec![("drafts", Json::arr(vec![]))]);
        let bad_kind = Json::obj(vec![("kind", Json::str("nope")), ("id", Json::Int(1))]);
        assert!(m.run(&good, &bad_kind).is_err());
        let no_id = Json::obj(vec![("kind", Json::str("editDraft"))]);
        assert!(m.run(&good, &no_id).is_err());
        let bad_state = Json::obj(vec![("drafts", Json::Int(3))]);
        let ok = Json::obj(vec![("kind", Json::str("editDraft")), ("id", Json::Int(1))]);
        assert!(m.run(&bad_state, &ok).is_err());
        assert!(Effect::from_json(&Json::obj(vec![("effect", Json::str("zzz"))])).is_err());
    }
}
