use fleet_command_core::json::{parse, Json};
use fleet_command_core::vectors::{check_machine, load_module_vectors, vector_path, Machine};

const MODULES: [(&str, usize); 8] = [
    ("InitiativeLifecycle", 45),
    ("InitiativeProgress", 35),
    ("DispatchQueue", 30),
    ("FleetLiveness", 35),
    ("DecisionCustody", 35),
    ("ScopedCosThread", 30),
    ("CompletedLedger", 30),
    ("CanonicalViewModel", 35),
];

#[test]
fn all_vector_files_reprint_byte_identical() {
    let mut total = 0;
    for (name, count) in MODULES.iter() {
        let path = vector_path(name);
        let text = std::fs::read_to_string(&path).unwrap();
        let doc = parse(&text).unwrap();
        let printed = doc.to_string_sorted();
        assert_eq!(printed.trim_end_matches('\n'), text.trim_end_matches('\n'), "{}", name);
        let vectors = load_module_vectors(name).unwrap();
        assert_eq!(vectors.len(), *count, "{}", name);
        total += vectors.len();
    }
    assert_eq!(total, 275);
}

struct NullMachine;

impl Machine for NullMachine {
    fn module(&self) -> &'static str {
        "DispatchQueue"
    }
    fn run(&self, initial: &Json, _action: &Json) -> Result<(Json, Vec<Json>), String> {
        Ok((initial.clone(), vec![]))
    }
}

#[test]
fn null_machine_reports_mismatches() {
    let bad = check_machine(&NullMachine).unwrap_err();
    assert!(!bad.is_empty());
    assert!(bad[0].contains("expected"));
    assert!(bad[0].starts_with("DispatchQueue-"));
}
