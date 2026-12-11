//! Golden-vector loading and the machine checker.

use crate::json::{parse, Json};

#[derive(Debug, Clone)]
pub struct Vector {
    pub id: String,
    pub name: String,
    pub initial: Json,
    pub action: Json,
    pub expected_state: Json,
    pub expected_effects: Vec<Json>,
}

pub trait Machine {
    fn module(&self) -> &'static str;
    /// Returns the new state and the effects list. Err means a malformed action, never a refusal.
    fn run(&self, initial: &Json, action: &Json) -> Result<(Json, Vec<Json>), String>;
}

/// Path of a module's vector file.
pub fn vector_path(module: &str) -> String {
    format!(
        "{}/../../fsm/FleetCommandFsm/vectors/{}.json",
        env!("CARGO_MANIFEST_DIR"),
        module
    )
}

pub fn load_module_vectors(module: &str) -> Result<Vec<Vector>, String> {
    let path = vector_path(module);
    let text = match std::fs::read_to_string(&path) {
        Ok(t) => t,
        Err(e) => return Err(format!("cannot read {}: {}", path, e)),
    };
    let doc = parse(&text)?;
    match doc.get("module").and_then(|m| m.as_str()) {
        Some(m) if m == module => {}
        _ => return Err(format!("{}: module field is not {}", path, module)),
    }
    let list = match doc.get("vectors").and_then(|v| v.as_arr()) {
        Some(l) => l,
        None => return Err(format!("{}: vectors is not an array", path)),
    };
    let mut out = Vec::new();
    for (i, item) in list.iter().enumerate() {
        let id = match item.get("id").and_then(|x| x.as_str()) {
            Some(s) => s.to_string(),
            None => return Err(format!("vector {}: missing id", i)),
        };
        let name = match item.get("name").and_then(|x| x.as_str()) {
            Some(s) => s.to_string(),
            None => return Err(format!("{}: missing name", id)),
        };
        let initial = match item.get("initial") {
            Some(x) => x.clone(),
            None => return Err(format!("{}: missing initial", id)),
        };
        let action = match item.get("action") {
            Some(x) => x.clone(),
            None => return Err(format!("{}: missing action", id)),
        };
        let expected = match item.get("expected") {
            Some(x) => x,
            None => return Err(format!("{}: missing expected", id)),
        };
        let state = match expected.get("state") {
            Some(x) => x.clone(),
            None => return Err(format!("{}: missing expected.state", id)),
        };
        let effects = match expected.get("effects").and_then(|x| x.as_arr()) {
            Some(x) => x.clone(),
            None => return Err(format!("{}: missing expected.effects", id)),
        };
        out.push(Vector {
            id,
            name,
            initial,
            action,
            expected_state: state,
            expected_effects: effects,
        });
    }
    Ok(out)
}

/// Structural equality: object key order is ignored, array order is kept.
pub fn json_equal(a: &Json, b: &Json) -> bool {
    match (a, b) {
        (Json::Arr(x), Json::Arr(y)) => {
            if x.len() != y.len() {
                return false;
            }
            for i in 0..x.len() {
                if !json_equal(&x[i], &y[i]) {
                    return false;
                }
            }
            true
        }
        (Json::Obj(x), Json::Obj(y)) => {
            if x.len() != y.len() {
                return false;
            }
            for (k, v) in x.iter() {
                match b.get(k) {
                    Some(w) => {
                        if !json_equal(v, w) {
                            return false;
                        }
                    }
                    None => return false,
                }
            }
            true
        }
        _ => a == b,
    }
}

/// Runs every vector of the machine's module; Ok(count) or the list of mismatches.
pub fn check_machine(machine: &dyn Machine) -> Result<usize, Vec<String>> {
    let vectors = match load_module_vectors(machine.module()) {
        Ok(v) => v,
        Err(e) => return Err(vec![e]),
    };
    let mut bad: Vec<String> = Vec::new();
    for v in vectors.iter() {
        let want = Json::obj(vec![
            ("state", v.expected_state.clone()),
            ("effects", Json::arr(v.expected_effects.clone())),
        ]);
        match machine.run(&v.initial, &v.action) {
            Ok((state, effects)) => {
                let got = Json::obj(vec![("state", state), ("effects", Json::arr(effects))]);
                if !json_equal(&want, &got) {
                    bad.push(format!(
                        "{}: expected {} got {}",
                        v.id,
                        want.to_string_sorted(),
                        got.to_string_sorted()
                    ));
                }
            }
            Err(e) => bad.push(format!(
                "{}: expected {} got error {}",
                v.id,
                want.to_string_sorted(),
                e
            )),
        }
    }
    if bad.is_empty() {
        Ok(vectors.len())
    } else {
        Err(bad)
    }
}
