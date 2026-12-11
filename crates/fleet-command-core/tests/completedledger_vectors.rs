use fleet_command_core::completedledger::CompletedLedgerMachine;
use fleet_command_core::vectors::check_machine;

#[test]
fn completedledger_vectors_all_pass() {
    match check_machine(&CompletedLedgerMachine) {
        Ok(n) => assert_eq!(n, 30),
        Err(errs) => panic!("vector failures: {:?}", errs),
    }
}
