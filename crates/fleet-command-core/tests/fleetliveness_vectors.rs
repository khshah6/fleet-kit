use fleet_command_core::fleetliveness::FleetLivenessMachine;
use fleet_command_core::vectors::check_machine;

#[test]
fn fleetliveness_golden_vectors_hold() {
    let result = check_machine(&FleetLivenessMachine);
    assert_eq!(result, Ok(35));
}
