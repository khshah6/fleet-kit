//! One table of the eight machines and their expected vector counts.

use crate::canonicalviewmodel::CanonicalViewModelMachine;
use crate::completedledger::CompletedLedgerMachine;
use crate::decisioncustody::DecisionCustodyMachine;
use crate::dispatchqueue::DispatchQueueMachine;
use crate::fleetliveness::FleetLivenessMachine;
use crate::initiativelifecycle::InitiativeLifecycleMachine;
use crate::initiativeprogress::InitiativeProgressMachine;
use crate::scopedcosthread::ScopedCosThreadMachine;
use crate::vectors::Machine;

pub const TOTAL_VECTORS: usize = 275;

pub fn machines() -> Vec<(&'static str, Box<dyn Machine>, usize)> {
    let mut v: Vec<(&'static str, Box<dyn Machine>, usize)> = Vec::new();
    v.push(("CanonicalViewModel", Box::new(CanonicalViewModelMachine), 35));
    v.push(("CompletedLedger", Box::new(CompletedLedgerMachine), 30));
    v.push(("DecisionCustody", Box::new(DecisionCustodyMachine), 35));
    v.push(("DispatchQueue", Box::new(DispatchQueueMachine), 30));
    v.push(("FleetLiveness", Box::new(FleetLivenessMachine), 35));
    v.push(("InitiativeLifecycle", Box::new(InitiativeLifecycleMachine), 45));
    v.push(("InitiativeProgress", Box::new(InitiativeProgressMachine), 35));
    v.push(("ScopedCosThread", Box::new(ScopedCosThreadMachine), 30));
    v
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn counts_add_up() {
        let mut total = 0;
        for (_, _, n) in machines().iter() {
            total += *n;
        }
        assert_eq!(total, TOTAL_VECTORS);
    }
}
