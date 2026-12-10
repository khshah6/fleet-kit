use fleet_command_core::registry;
use fleet_command_core::vectors::check_machine;

#[test]
fn every_machine_replays_its_vectors() {
    let mut total = 0;
    for (name, machine, expected) in registry::machines().iter() {
        match check_machine(machine.as_ref()) {
            Ok(n) => {
                assert_eq!(n, *expected, "{}", name);
                total += n;
            }
            Err(errs) => panic!("{}: {}", name, errs.join("; ")),
        }
    }
    assert_eq!(total, registry::TOTAL_VECTORS);
}

#[test]
fn names_match_and_are_unique() {
    let mut seen: Vec<String> = Vec::new();
    for (name, machine, _) in registry::machines().iter() {
        assert_eq!(*name, machine.module());
        assert!(!seen.contains(&name.to_string()), "duplicate {}", name);
        seen.push(name.to_string());
    }
    assert_eq!(seen.len(), 8);
}
