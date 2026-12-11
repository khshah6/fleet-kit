use fleet_command_core::scopedcosthread::ScopedCosThreadMachine;
use fleet_command_core::vectors::check_machine;

#[test]
fn scopedcosthread_vectors_all_pass() {
    match check_machine(&ScopedCosThreadMachine) {
        Ok(n) => assert_eq!(n, 30),
        Err(errs) => panic!("vector failures: {:?}", errs),
    }
}
