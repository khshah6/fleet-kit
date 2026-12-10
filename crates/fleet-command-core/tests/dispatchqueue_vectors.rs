use fleet_command_core::dispatchqueue::DispatchQueueMachine;
use fleet_command_core::vectors::check_machine;

#[test]
fn dispatchqueue_vectors_all_pass() {
    match check_machine(&DispatchQueueMachine) {
        Ok(n) => assert_eq!(n, 30),
        Err(errs) => panic!("vector failures: {:?}", errs),
    }
}
