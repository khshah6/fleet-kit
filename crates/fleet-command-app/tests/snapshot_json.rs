use fleet_command_app::snapshot_json::{KEYS, snapshot_from_json, snapshot_to_json};
use fleet_command_app::{demo_snapshot, run_with_snapshot};

fn args(v: &[&str]) -> Vec<String> {
    v.iter().map(|s| s.to_string()).collect()
}

#[test]
fn round_trip_equals_demo() {
    let text = snapshot_to_json(&demo_snapshot());
    assert_eq!(snapshot_from_json(&text), Ok(demo_snapshot()));
}

#[test]
fn output_has_the_eight_keys() {
    let text = snapshot_to_json(&demo_snapshot());
    for k in KEYS.iter() {
        assert!(text.contains(&format!("\"{}\"", k)));
    }
    assert_eq!(KEYS.len(), 8);
}

#[test]
fn missing_key_is_err() {
    let doc = fleet_command_core::json::parse(&snapshot_to_json(&demo_snapshot()));
    let mut pairs = match doc {
        Ok(fleet_command_core::json::Json::Obj(p)) => p,
        _ => Vec::new(),
    };
    assert_eq!(pairs.len(), 8);
    pairs.retain(|(k, _)| k != "ledger");
    let text = fleet_command_core::json::Json::Obj(pairs).to_string_sorted();
    let e = snapshot_from_json(&text).unwrap_err();
    assert!(e.starts_with("ledger:"));
}

#[test]
fn wrong_type_is_err() {
    let e = snapshot_from_json("{\"life\": 3}").unwrap_err();
    assert!(e.starts_with("life:"));
}

#[test]
fn empty_string_is_err() {
    assert!(snapshot_from_json("").is_err());
}

#[test]
fn null_is_err() {
    assert!(snapshot_from_json("null").is_err());
}

#[test]
fn garbage_is_err() {
    assert!(snapshot_from_json("not json {{{").is_err());
}

#[test]
fn snapshot_list_still_lists_six_ids() {
    let text = snapshot_to_json(&demo_snapshot());
    let (code, out) = run_with_snapshot(&args(&["--snapshot", "x", "--list"]), Some(&text));
    assert_eq!(code, 0);
    assert_eq!(out.lines().count(), 6);
}

#[test]
fn dump_demo_parses_back() {
    let (code, out) = run_with_snapshot(&args(&["--dump-demo"]), None);
    assert_eq!(code, 0);
    assert!(out.ends_with('\n'));
    assert_eq!(snapshot_from_json(&out), Ok(demo_snapshot()));
}

#[test]
fn snapshot_without_text_exits_two() {
    let (code, out) = run_with_snapshot(&args(&["--snapshot", "x"]), None);
    assert_eq!(code, 2);
    assert!(out.contains("snapshot unreadable"));
}

#[test]
fn bad_snapshot_text_exits_two() {
    let (code, _) = run_with_snapshot(&args(&["--snapshot", "x"]), Some("garbage"));
    assert_eq!(code, 2);
}

#[test]
fn extra_key_is_err() {
    let text = snapshot_to_json(&demo_snapshot()).replacen("{", "{\"stray\": 1,", 1);
    let e = snapshot_from_json(&text).unwrap_err();
    assert!(e.starts_with("stray:"));
}

#[test]
fn duplicate_key_is_err() {
    let text = snapshot_to_json(&demo_snapshot()).replacen("{", "{\"life\": 1,", 1);
    let e = snapshot_from_json(&text).unwrap_err();
    assert!(e.starts_with("life:"));
}

#[test]
fn snapshot_flag_without_path_exits_two() {
    let (code, out) = run_with_snapshot(&args(&["--snapshot"]), None);
    assert_eq!(code, 2);
    assert!(out.contains("needs a path"));
}

fn without_board(text: &str) -> String {
    let doc = fleet_command_core::json::parse(text);
    let mut pairs = match doc {
        Ok(fleet_command_core::json::Json::Obj(p)) => p,
        _ => Vec::new(),
    };
    pairs.retain(|(k, _)| k != "board");
    fleet_command_core::json::Json::Obj(pairs).to_string_sorted()
}

#[test]
fn seven_key_snapshot_without_board_still_parses() {
    let text = without_board(&snapshot_to_json(&demo_snapshot()));
    assert!(!text.contains("\"board\""));
    assert_eq!(snapshot_from_json(&text).map(|s| s.board), Ok(fleet_command_app::empty_board()));
    assert_eq!(snapshot_from_json(&text).map(|s| s.life), Ok(demo_snapshot().life));
}

#[test]
fn board_is_the_first_panel_id() {
    assert_eq!(KEYS[0], "board");
    assert_eq!(fleet_command_views::PANEL_IDS[0], "board");
}

#[test]
fn board_json_round_trips() {
    let text = snapshot_to_json(&demo_snapshot());
    assert_eq!(snapshot_from_json(&text).map(|s| s.board), Ok(demo_snapshot().board));
    assert!(!demo_snapshot().board.model.initiatives.is_empty());
}

#[test]
fn bad_board_is_err() {
    let e = snapshot_from_json("{\"board\": 3}").unwrap_err();
    assert!(e.starts_with("board:"));
}

#[test]
fn unknown_key_is_still_rejected_without_board() {
    let text = without_board(&snapshot_to_json(&demo_snapshot())).replacen("{", "{\"stray\": 1,", 1);
    let e = snapshot_from_json(&text).unwrap_err();
    assert!(e.starts_with("stray:"));
}
