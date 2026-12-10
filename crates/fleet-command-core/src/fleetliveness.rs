//! FleetLiveness: Ops Center telemetry join and Health Pill rollup.
//! Port of fsm/FleetCommandFsm/FleetLiveness.lean. A refusal is a value (`NotFound`).

use crate::json::Json;
use crate::vectors::Machine;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Beat {
    Fresh,
    Stale,
    Gone,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Act {
    Busy,
    Idle,
    Blocked,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Sev {
    Ok,
    Silent,
    Dead,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Row {
    pub id: i64,
    pub beat: Beat,
    pub act: Act,
    pub owner: bool,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct State {
    pub rows: Vec<Row>,
    pub pill: Sev,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Action {
    Report { id: i64, beat: Beat, act: Act },
    SetOwner { id: i64, owner: bool },
    Remove { id: i64 },
    Rollup,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Effect {
    Verdict { id: i64, sev: Sev },
    Removed { id: i64 },
    NotFound { id: i64 },
    Pill { sev: Sev },
}

pub fn dead_cond(b: Beat, a: Act) -> bool {
    if a == Act::Busy {
        return false;
    }
    b != Beat::Fresh
}

pub fn silent_cond(b: Beat, a: Act, o: bool) -> bool {
    match a {
        Act::Busy => b != Beat::Fresh,
        Act::Blocked => !o,
        Act::Idle => false,
    }
}

pub fn alarms(b: Beat, a: Act, o: bool) -> Vec<Sev> {
    if dead_cond(b, a) {
        vec![Sev::Dead]
    } else if silent_cond(b, a, o) {
        vec![Sev::Silent]
    } else {
        Vec::new()
    }
}

pub fn verdict(b: Beat, a: Act, o: bool) -> Sev {
    let al = alarms(b, a, o);
    if al.is_empty() {
        Sev::Ok
    } else {
        al[0]
    }
}

pub fn rank(s: Sev) -> u32 {
    match s {
        Sev::Ok => 0,
        Sev::Silent => 1,
        Sev::Dead => 2,
    }
}

pub fn sev_max(a: Sev, b: Sev) -> Sev {
    if rank(a) <= rank(b) {
        b
    } else {
        a
    }
}

pub fn verdict_of(r: &Row) -> Sev {
    verdict(r.beat, r.act, r.owner)
}

pub fn pill_of(rows: &[Row]) -> Sev {
    let mut p = Sev::Ok;
    for r in rows {
        p = sev_max(verdict_of(r), p);
    }
    p
}

pub fn mk_state(rows: Vec<Row>) -> State {
    let pill = pill_of(&rows);
    State { rows: rows, pill: pill }
}

fn find_row(rows: &[Row], id: i64) -> Option<Row> {
    for r in rows {
        if r.id == id {
            return Some(r.clone());
        }
    }
    None
}

pub fn step(state: &State, action: &Action) -> (State, Vec<Effect>) {
    match action {
        Action::Report { id, beat, act } => {
            let known = find_row(&state.rows, *id);
            let mut rows: Vec<Row> = Vec::new();
            let mut owner = false;
            match known {
                Some(k) => {
                    owner = k.owner;
                    for r in &state.rows {
                        if r.id == *id {
                            rows.push(Row { id: r.id, beat: *beat, act: *act, owner: r.owner });
                        } else {
                            rows.push(r.clone());
                        }
                    }
                }
                None => {
                    rows = state.rows.clone();
                    rows.push(Row { id: *id, beat: *beat, act: *act, owner: false });
                }
            }
            let pill = pill_of(&rows);
            let effects = vec![
                Effect::Verdict { id: *id, sev: verdict(*beat, *act, owner) },
                Effect::Pill { sev: pill },
            ];
            (mk_state(rows), effects)
        }
        Action::SetOwner { id, owner } => match find_row(&state.rows, *id) {
            None => (state.clone(), vec![Effect::NotFound { id: *id }]),
            Some(k) => {
                let mut rows: Vec<Row> = Vec::new();
                for r in &state.rows {
                    if r.id == *id {
                        rows.push(Row { id: r.id, beat: r.beat, act: r.act, owner: *owner });
                    } else {
                        rows.push(r.clone());
                    }
                }
                let pill = pill_of(&rows);
                let effects = vec![
                    Effect::Verdict { id: *id, sev: verdict(k.beat, k.act, *owner) },
                    Effect::Pill { sev: pill },
                ];
                (mk_state(rows), effects)
            }
        },
        Action::Remove { id } => match find_row(&state.rows, *id) {
            None => (state.clone(), vec![Effect::NotFound { id: *id }]),
            Some(_) => {
                let mut rows: Vec<Row> = Vec::new();
                for r in &state.rows {
                    if r.id != *id {
                        rows.push(r.clone());
                    }
                }
                let pill = pill_of(&rows);
                (mk_state(rows), vec![Effect::Removed { id: *id }, Effect::Pill { sev: pill }])
            }
        },
        Action::Rollup => {
            let pill = pill_of(&state.rows);
            (mk_state(state.rows.clone()), vec![Effect::Pill { sev: pill }])
        }
    }
}

// ---- JSON encoding ----

fn field<'a>(j: &'a Json, name: &str) -> Result<&'a Json, String> {
    match j.get(name) {
        Some(v) => Ok(v),
        None => Err(format!("missing field {}", name)),
    }
}

fn str_field(j: &Json, name: &str) -> Result<String, String> {
    match field(j, name)?.as_str() {
        Some(s) => Ok(s.to_string()),
        None => Err(format!("field {} is not a string", name)),
    }
}

fn id_field(j: &Json) -> Result<i64, String> {
    match field(j, "id")?.as_i64() {
        Some(n) => {
            if n < 0 {
                Err("id must be a natural number".to_string())
            } else {
                Ok(n)
            }
        }
        None => Err("field id is not an integer".to_string()),
    }
}

fn bool_field(j: &Json, name: &str) -> Result<bool, String> {
    match field(j, name)?.as_bool() {
        Some(b) => Ok(b),
        None => Err(format!("field {} is not a boolean", name)),
    }
}

pub fn beat_from_str(s: &str) -> Result<Beat, String> {
    match s {
        "fresh" => Ok(Beat::Fresh),
        "stale" => Ok(Beat::Stale),
        "gone" => Ok(Beat::Gone),
        _ => Err(format!("unknown beat {}", s)),
    }
}

pub fn beat_to_str(b: Beat) -> &'static str {
    match b {
        Beat::Fresh => "fresh",
        Beat::Stale => "stale",
        Beat::Gone => "gone",
    }
}

pub fn act_from_str(s: &str) -> Result<Act, String> {
    match s {
        "busy" => Ok(Act::Busy),
        "idle" => Ok(Act::Idle),
        "blocked" => Ok(Act::Blocked),
        _ => Err(format!("unknown act {}", s)),
    }
}

pub fn act_to_str(a: Act) -> &'static str {
    match a {
        Act::Busy => "busy",
        Act::Idle => "idle",
        Act::Blocked => "blocked",
    }
}

pub fn sev_from_str(s: &str) -> Result<Sev, String> {
    match s {
        "ok" => Ok(Sev::Ok),
        "silent" => Ok(Sev::Silent),
        "dead" => Ok(Sev::Dead),
        _ => Err(format!("unknown sev {}", s)),
    }
}

pub fn sev_to_str(s: Sev) -> &'static str {
    match s {
        Sev::Ok => "ok",
        Sev::Silent => "silent",
        Sev::Dead => "dead",
    }
}

pub fn row_from_json(j: &Json) -> Result<Row, String> {
    Ok(Row {
        id: id_field(j)?,
        beat: beat_from_str(&str_field(j, "beat")?)?,
        act: act_from_str(&str_field(j, "act")?)?,
        owner: bool_field(j, "owner")?,
    })
}

pub fn row_to_json(r: &Row) -> Json {
    Json::obj(vec![
        ("act", Json::str(act_to_str(r.act))),
        ("beat", Json::str(beat_to_str(r.beat))),
        ("id", Json::Int(r.id)),
        ("owner", Json::Bool(r.owner)),
    ])
}

pub fn state_from_json(j: &Json) -> Result<State, String> {
    let arr = match field(j, "rows")?.as_arr() {
        Some(a) => a,
        None => return Err("field rows is not an array".to_string()),
    };
    let mut rows: Vec<Row> = Vec::new();
    for item in arr {
        rows.push(row_from_json(item)?);
    }
    let pill = sev_from_str(&str_field(j, "pill")?)?;
    Ok(State { rows: rows, pill: pill })
}

pub fn state_to_json(s: &State) -> Json {
    let mut rows: Vec<Json> = Vec::new();
    for r in &s.rows {
        rows.push(row_to_json(r));
    }
    Json::obj(vec![("pill", Json::str(sev_to_str(s.pill))), ("rows", Json::arr(rows))])
}

pub fn action_from_json(j: &Json) -> Result<Action, String> {
    let kind = str_field(j, "kind")?;
    match kind.as_str() {
        "report" => Ok(Action::Report {
            id: id_field(j)?,
            beat: beat_from_str(&str_field(j, "beat")?)?,
            act: act_from_str(&str_field(j, "act")?)?,
        }),
        "setOwner" => Ok(Action::SetOwner { id: id_field(j)?, owner: bool_field(j, "owner")? }),
        "remove" => Ok(Action::Remove { id: id_field(j)? }),
        "rollup" => Ok(Action::Rollup),
        _ => Err(format!("unknown action kind {}", kind)),
    }
}

pub fn action_to_json(a: &Action) -> Json {
    match a {
        Action::Report { id, beat, act } => Json::obj(vec![
            ("act", Json::str(act_to_str(*act))),
            ("beat", Json::str(beat_to_str(*beat))),
            ("id", Json::Int(*id)),
            ("kind", Json::str("report")),
        ]),
        Action::SetOwner { id, owner } => Json::obj(vec![
            ("id", Json::Int(*id)),
            ("kind", Json::str("setOwner")),
            ("owner", Json::Bool(*owner)),
        ]),
        Action::Remove { id } => {
            Json::obj(vec![("id", Json::Int(*id)), ("kind", Json::str("remove"))])
        }
        Action::Rollup => Json::obj(vec![("kind", Json::str("rollup"))]),
    }
}

pub fn effect_from_json(j: &Json) -> Result<Effect, String> {
    let kind = str_field(j, "kind")?;
    match kind.as_str() {
        "verdict" => Ok(Effect::Verdict { id: id_field(j)?, sev: sev_from_str(&str_field(j, "sev")?)? }),
        "removed" => Ok(Effect::Removed { id: id_field(j)? }),
        "notFound" => Ok(Effect::NotFound { id: id_field(j)? }),
        "pill" => Ok(Effect::Pill { sev: sev_from_str(&str_field(j, "sev")?)? }),
        _ => Err(format!("unknown effect kind {}", kind)),
    }
}

pub fn effect_to_json(e: &Effect) -> Json {
    match e {
        Effect::Verdict { id, sev } => Json::obj(vec![
            ("id", Json::Int(*id)),
            ("kind", Json::str("verdict")),
            ("sev", Json::str(sev_to_str(*sev))),
        ]),
        Effect::Removed { id } => {
            Json::obj(vec![("id", Json::Int(*id)), ("kind", Json::str("removed"))])
        }
        Effect::NotFound { id } => {
            Json::obj(vec![("id", Json::Int(*id)), ("kind", Json::str("notFound"))])
        }
        Effect::Pill { sev } => {
            Json::obj(vec![("kind", Json::str("pill")), ("sev", Json::str(sev_to_str(*sev)))])
        }
    }
}

pub struct FleetLivenessMachine;

impl Machine for FleetLivenessMachine {
    fn module(&self) -> &'static str {
        "FleetLiveness"
    }

    fn run(&self, initial: &Json, action: &Json) -> Result<(Json, Vec<Json>), String> {
        let state = state_from_json(initial)?;
        let act = action_from_json(action)?;
        let (next, effects) = step(&state, &act);
        let mut out: Vec<Json> = Vec::new();
        for e in &effects {
            out.push(effect_to_json(e));
        }
        Ok((state_to_json(&next), out))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const BEATS: [Beat; 3] = [Beat::Fresh, Beat::Stale, Beat::Gone];
    const ACTS: [Act; 3] = [Act::Busy, Act::Idle, Act::Blocked];

    fn row(id: i64, beat: Beat, act: Act, owner: bool) -> Row {
        Row { id: id, beat: beat, act: act, owner: owner }
    }

    #[test]
    fn dead_suppresses_lower_alarms() {
        for b in BEATS.iter() {
            for a in ACTS.iter() {
                for o in [true, false].iter() {
                    if dead_cond(*b, *a) {
                        assert_eq!(alarms(*b, *a, *o), vec![Sev::Dead]);
                    }
                }
            }
        }
    }

    #[test]
    fn busy_never_misclassified_dead() {
        for b in BEATS.iter() {
            for o in [true, false].iter() {
                assert!(verdict(*b, Act::Busy, *o) != Sev::Dead);
            }
        }
    }

    #[test]
    fn blocked_without_owner_label_flags_silent() {
        assert_eq!(verdict(Beat::Fresh, Act::Blocked, false), Sev::Silent);
        for b in BEATS.iter() {
            assert!(verdict(*b, Act::Blocked, false) != Sev::Ok);
        }
    }

    #[test]
    fn health_pill_reflects_worst_severity() {
        let rows = vec![
            row(1, Beat::Fresh, Act::Busy, false),
            row(2, Beat::Stale, Act::Idle, false),
            row(3, Beat::Fresh, Act::Blocked, false),
        ];
        let pill = pill_of(&rows);
        assert_eq!(pill, Sev::Dead);
        for r in &rows {
            assert!(rank(verdict_of(r)) <= rank(pill));
        }
        assert!(rows.iter().any(|r| verdict_of(r) == pill));
        assert_eq!(pill_of(&[]), Sev::Ok);
        let ok_rows = vec![row(1, Beat::Fresh, Act::Idle, false)];
        assert_eq!(pill_of(&ok_rows), Sev::Ok);
    }

    #[test]
    fn sev_max_is_one_of_its_arguments_and_bounds_both() {
        let all = [Sev::Ok, Sev::Silent, Sev::Dead];
        for a in all.iter() {
            for b in all.iter() {
                let m = sev_max(*a, *b);
                assert!(m == *a || m == *b);
                assert!(rank(*a) <= rank(m) && rank(*b) <= rank(m));
            }
        }
    }

    #[test]
    fn unknown_worker_is_a_refusal_value() {
        let s = mk_state(vec![row(1, Beat::Fresh, Act::Idle, false)]);
        let (n, e) = step(&s, &Action::SetOwner { id: 9, owner: true });
        assert_eq!(n, s);
        assert_eq!(e, vec![Effect::NotFound { id: 9 }]);
        let (n2, e2) = step(&s, &Action::Remove { id: 9 });
        assert_eq!(n2, s);
        assert_eq!(e2, vec![Effect::NotFound { id: 9 }]);
    }

    #[test]
    fn report_keeps_owner_and_position() {
        let s = mk_state(vec![
            row(1, Beat::Fresh, Act::Blocked, true),
            row(2, Beat::Fresh, Act::Idle, false),
        ]);
        let (n, _) = step(&s, &Action::Report { id: 1, beat: Beat::Fresh, act: Act::Idle });
        assert_eq!(n.rows[0], row(1, Beat::Fresh, Act::Idle, true));
        assert_eq!(n.rows[1].id, 2);
    }

    #[test]
    fn malformed_payload_fails_closed() {
        let m = FleetLivenessMachine;
        let state = Json::obj(vec![("pill", Json::str("ok")), ("rows", Json::arr(vec![]))]);
        let bad_kind = Json::obj(vec![("kind", Json::str("explode"))]);
        assert!(m.run(&state, &bad_kind).is_err());
        let bad_beat = Json::obj(vec![
            ("act", Json::str("busy")),
            ("beat", Json::str("warm")),
            ("id", Json::Int(1)),
            ("kind", Json::str("report")),
        ]);
        assert!(m.run(&state, &bad_beat).is_err());
        let bad_state = Json::obj(vec![("pill", Json::str("ok"))]);
        let rollup = Json::obj(vec![("kind", Json::str("rollup"))]);
        assert!(m.run(&bad_state, &rollup).is_err());
        assert!(m.run(&state, &Json::Null).is_err());
    }

    #[test]
    fn json_round_trip() {
        let s = mk_state(vec![row(4, Beat::Gone, Act::Blocked, true)]);
        let back = state_from_json(&state_to_json(&s)).unwrap();
        assert_eq!(back, s);
        assert_eq!(FleetLivenessMachine.module(), "FleetLiveness");
    }
}
