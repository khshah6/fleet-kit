import Lean.Data.Json

/-! A machine as the kernel sees it: JSON in, JSON out. The policy stays in the machine's own
Lean module; an adapter (Json/<Name>.lean) only decodes, calls `step` and encodes.
Not compiled in this sandbox (no Lean toolchain). -/

namespace FleetKernel

structure Machine where
  name : String
  step : Lean.Json → Lean.Json → Except String (Lean.Json × Array Lean.Json)

end FleetKernel
