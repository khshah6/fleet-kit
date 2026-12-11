# fleet-kernel: the four service methods

The kernel (`fsm/FleetKernel/Rpc.lean`) serves, besides `kernel.hello/step/replay/shutdown`, four methods named by the
owner: `wake_decision`, `plan_wave`, `schedule_next`, `check_disjointness`. The code is
`fsm/FleetKernel/Services.lean`: decode JSON, call the spec function, encode. It holds no policy.

**The JSON shapes are the author's choice** (the owner named only the methods). Field names equal the Lean field names
of `PlanItem`, `Deliverable`, `WaveProgress` and `SchedItem`. **NOT verified:** Lean was never run (no toolchain here);
only static python tests check this contract.

Every decode failure is a JSON-RPC error `-32602` ("Invalid params") with a short `data` reason; no method raises.
Unknown method `-32601`, bad envelope `-32600`, parse error `-32700` are unchanged.

## check_disjointness
Calls `FeatureDagPlan.findOverlappingParallel` and `checkParallelDisjoint`. Concurrency is derived from `deps`.
Roles: `contract`, `core`, `surface`, `wiring`.

```json
{"items":[{"slug":"a","deliverableId":"d1","role":"core","files":["x.rs"],"deps":[],"priority":1},
          {"slug":"b","deliverableId":"d1","role":"wiring","files":["x.rs"],"deps":[],"priority":2}]}
```
Result: `{"disjoint":false,"overlap":{"a":"a","b":"b"}}` (`overlap` is `null` when disjoint).

## plan_wave
Calls `validateFeatureDagPlan`, `checkAcyclic`, `waveReady` and, when `history` is given, `decideNextWaveProgress`.
Optional params are read by `planWave` in `Services.lean` (decoders `decodeDeliverable`, `decodeProgress`,
`decodeJudge`); `history` is newest first, `review_after` defaults to 2, an absent `judge` means no verdict. A present
field of the wrong type is `-32602`.

```json
{"items":[{"slug":"a","deliverableId":"d1","role":"wiring","files":["x.rs"],"deps":[],"priority":1}],
 "landed":[],"review_after":2,
 "history":[{"krMoved":false,"routeApiTouch":false,"plumbingOrDocsOnly":true}]}
```
Result: `{"valid":bool,"errors":["<refusal tag and arguments>"],"ready":["a"],"decision":null}`. `decision` is a string
such as `planNormal`, `planWiringOnly` or `pauseAndAsk:judgeUnavailable`. `ready` is empty when the DAG has a cycle.

## schedule_next
Calls `ScheduleScore.effectivePriority`; ties use the module's `itemLt`. `open_in_initiative` maps an initiative id to
its open-item count (missing means 0). Item ids must be unique.

```json
{"items":[{"id":"i1","initiativeId":"ini-a","goalPriority":1,"initiativePriority":2,"itemPriority":3}],
 "open_in_initiative":{"ini-a":1}}
```
Result: `{"order":["i1"],"priorities":[{"id":"i1","priority":1000000000000}]}`; `order` lists the best first.

## wake_decision
Calls `FleetKernel.Json.InitiativeFsm.machine.step` with no rewriting: the same `state` and `event` JSON as
`kernel.step` for machine `InitiativeFsm` (shapes in `fsm/FleetKitFsm/vectors/InitiativeFsm.json`).

```json
{"state":{},"event":{}}
```
Result: `{"state":<new state>,"effects":[<effect>...]}`.
