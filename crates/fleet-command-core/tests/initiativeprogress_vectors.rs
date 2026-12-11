use fleet_command_core::initiativeprogress::InitiativeProgressMachine;
use fleet_command_core::vectors::check_machine;

#[test]
fn initiativeprogress_vectors_all_pass() {
    match check_machine(&InitiativeProgressMachine) {
        Ok(n) => assert_eq!(n, 35),
        Err(errs) => panic!("vector failures: {:?}", errs),
    }
}
