use fleet_command_core::canonicalviewmodel::CanonicalViewModelMachine;
use fleet_command_core::vectors::check_machine;

#[test]
fn canonicalviewmodel_vectors_all_hold() {
    let n = check_machine(&CanonicalViewModelMachine).expect("vectors must hold");
    assert_eq!(n, 35);
}
