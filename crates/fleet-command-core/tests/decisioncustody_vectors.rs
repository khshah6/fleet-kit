use fleet_command_core::decisioncustody::DecisionCustodyMachine;
use fleet_command_core::vectors::check_machine;

#[test]
fn decisioncustody_vectors_all_pass() {
    match check_machine(&DecisionCustodyMachine) {
        Ok(n) => assert_eq!(n, 35),
        Err(errs) => panic!("vector failures: {:?}", errs),
    }
}
