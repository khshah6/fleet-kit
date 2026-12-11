import FleetKernel.Machine
import FleetKernel.Json.CanonicalViewModel
import FleetKernel.Json.CompletedLedger
import FleetKernel.Json.DecisionCustody
import FleetKernel.Json.DispatchQueue
import FleetKernel.Json.FleetLiveness
import FleetKernel.Json.InitiativeFsm
import FleetKernel.Json.InitiativeLifecycle
import FleetKernel.Json.InitiativeProgress
import FleetKernel.Json.ScopedCosThread

/-! The machines the kernel serves, in a fixed order (alphabetical by machine name). Each new adapter is one new
file Json/<Name>.lean, one import and ONE new list entry. NOT verified: Lean was never run here. -/

namespace FleetKernel

def machines : List Machine := [
  FleetKernel.Json.CanonicalViewModel.machine,
  FleetKernel.Json.CompletedLedger.machine,
  FleetKernel.Json.DecisionCustody.machine,
  FleetKernel.Json.DispatchQueue.machine,
  FleetKernel.Json.FleetLiveness.machine,
  FleetKernel.Json.InitiativeFsm.machine,
  FleetKernel.Json.InitiativeLifecycle.machine,
  FleetKernel.Json.InitiativeProgress.machine,
  FleetKernel.Json.ScopedCosThread.machine
]

def findMachine (name : String) : Option Machine :=
  machines.find? (fun m => m.name == name)

end FleetKernel
