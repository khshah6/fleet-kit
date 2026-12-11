use fleet_command_core::initiativelifecycle::InitiativeLifecycleMachine;
use fleet_command_core::vectors::check_machine;

#[test]
fn initiativelifecycle_vectors_all_pass() {
    let n = check_machine(&InitiativeLifecycleMachine).expect("vectors must pass");
    assert_eq!(n, 45);
}
