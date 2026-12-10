import FleetCommandFsm.CanonicalViewModel
import FleetCommandFsm.CompletedLedger
import FleetCommandFsm.DecisionCustody
import FleetCommandFsm.DispatchQueue
import FleetCommandFsm.FleetLiveness
import FleetCommandFsm.InitiativeLifecycle
import FleetCommandFsm.InitiativeProgress
import FleetCommandFsm.ScopedCosThread

/-!
# FleetCommandFsm

Root module of the Fleet Command Lean library. It imports the eight Phase 0
modules (definitions only); their 275 golden vectors are under
`FleetCommandFsm/vectors`. The exporter and the Lean-side regeneration diff of
the vectors come when Lean runs in CI.
-/
