//! Read and write a whole `Snapshot` as JSON (format: docs/plans/fleet-command-snapshot-format.md).
use crate::Snapshot;
use fleet_command_core::canonicalviewmodel;
use fleet_command_core::completedledger;
use fleet_command_core::decisioncustody;
use fleet_command_core::dispatchqueue;
use fleet_command_core::fleetliveness;
use fleet_command_core::initiativelifecycle;
use fleet_command_core::initiativeprogress;
use fleet_command_core::json;
use fleet_command_core::json::Json;
use fleet_command_core::scopedcosthread;

/// The eight keys, in output order; `board` is optional on read, the other seven are required.
pub const KEYS: [&str; 8] = ["board", "life", "progress", "queue", "decisions", "liveness", "thread", "ledger"];

pub fn snapshot_to_json(s: &Snapshot) -> String {
    let doc = Json::obj(vec![
        ("board", canonicalviewmodel::state_to_json(&s.board)),
        ("life", initiativelifecycle::state_to_json(&s.life)),
        ("progress", initiativeprogress::state_to_json(&s.progress)),
        ("queue", dispatchqueue::state_to_json(&s.queue)),
        ("decisions", decisioncustody::state_to_json(&s.decisions)),
        ("liveness", fleetliveness::state_to_json(&s.liveness)),
        ("thread", s.thread.to_json()),
        ("ledger", completedledger::state_to_json(&s.ledger)),
    ]);
    doc.to_string_sorted()
}

fn field<'a>(doc: &'a Json, key: &str) -> Result<&'a Json, String> {
    match doc.get(key) {
        Some(v) => Ok(v),
        None => Err(format!("{}: missing key", key)),
    }
}

pub fn snapshot_from_json(text: &str) -> Result<Snapshot, String> {
    let doc = match json::parse(text) {
        Ok(d) => d,
        Err(e) => return Err(format!("snapshot: {}", e)),
    };
    if doc.as_obj().is_none() {
        return Err("snapshot: not a JSON object".to_string());
    }
    if let Some(pairs) = doc.as_obj() {
        for (n, (k, _)) in pairs.iter().enumerate() {
            for (m, (k2, _)) in pairs.iter().enumerate() {
                if n < m && k == k2 {
                    return Err(format!("{}: duplicate key", k));
                }
            }
            if !KEYS.contains(&k.as_str()) {
                return Err(format!("{}: unknown key", k));
            }
        }
    }
    let board = match doc.get("board") {
        None => crate::empty_board(),
        Some(v) => match canonicalviewmodel::state_from_json(v) {
            Ok(b) => b,
            Err(e) => return Err(format!("board: {}", e)),
        },
    };
    let life = match initiativelifecycle::state_from_json(field(&doc, "life")?) {
        Ok(v) => v,
        Err(e) => return Err(format!("life: {}", e)),
    };
    let progress = match initiativeprogress::state_from_json(field(&doc, "progress")?) {
        Ok(v) => v,
        Err(e) => return Err(format!("progress: {}", e)),
    };
    let queue = match dispatchqueue::state_from_json(field(&doc, "queue")?) {
        Ok(v) => v,
        Err(e) => return Err(format!("queue: {}", e)),
    };
    let decisions = match decisioncustody::state_from_json(field(&doc, "decisions")?) {
        Ok(v) => v,
        Err(e) => return Err(format!("decisions: {}", e)),
    };
    let liveness = match fleetliveness::state_from_json(field(&doc, "liveness")?) {
        Ok(v) => v,
        Err(e) => return Err(format!("liveness: {}", e)),
    };
    let thread = match scopedcosthread::State::from_json(field(&doc, "thread")?) {
        Ok(v) => v,
        Err(e) => return Err(format!("thread: {}", e)),
    };
    let ledger = match completedledger::state_from_json(field(&doc, "ledger")?) {
        Ok(v) => v,
        Err(e) => return Err(format!("ledger: {}", e)),
    };
    Ok(Snapshot {
        board: board,
        life: life,
        progress: progress,
        queue: queue,
        decisions: decisions,
        liveness: liveness,
        thread: thread,
        ledger: ledger,
    })
}
