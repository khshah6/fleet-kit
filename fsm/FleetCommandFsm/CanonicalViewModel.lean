/-!
CanonicalViewModel: the pure projection behind the Fleet Command views: the Home cards (five
facts each, calm when nothing is blocked) and the three-hop Repo graph
(Initiative -> Caretaker (1:1) -> Worker+Stage -> Repo).
Lean not compiled in this sandbox (no `lake`): the file was written blind; the integration
slice compiles it.

-- DESIGN CHOICE: the five facts of a Home card are: initiative id, worker count, blocked
-- worker count, done worker count and attention (`calm` exactly when no worker is blocked,
-- otherwise `needsYou`).
-- DESIGN CHOICE: a Caretaker is 1:1 with its Initiative (field `cid`); the Repo graph shown is
-- that of ONE initiative, with one `initCaretaker` edge, then per worker one
-- `caretakerWorker` edge (carrying the stage) and one `workerRepo` edge.
-- DESIGN CHOICE: the UI state is the shown view and the focused initiative; UI actions
-- (`showHome`, `showGraph`) never change the model; only `load` (a new snapshot) does, and it
-- returns to Home. A refusal is a value: `notFound iid` leaves the state unchanged.
-- DESIGN CHOICE: repositories are a closed local set of three fixture repositories.
-- UNIFY: Repo, Stage (worker state) and the initiative and caretaker ids with other modules.

The vectors below and vectors/CanonicalViewModel.json are the same data; the python test
tests/switchboard/test_fcmd_CanonicalViewModel.py fails if they differ.

JSON encoding of the golden vectors (vectors/CanonicalViewModel.json):
* Repo: "acme/web-app" | "acme/api-core" | "acme/data-pipe" (webApp, apiCore, dataPipe).
* Stage: "queued" | "running" | "blocked" | "done".
* Worker: {"repo", "stage", "wid": Nat}; Initiative: {"cid": Nat, "iid": Nat, "workers": [Worker...]}.
* State: {"model": {"initiatives": [Initiative...]}, "ui": {"focus": null | Nat, "view": "home" | "graph"}}.
* Action: {"kind": "showHome"} | {"kind": "showGraph", "iid"} | {"kind": "load", "model": Model}.
* Card: {"attention": "calm" | "needsYou", "blocked", "done", "iid", "workers"}.
* Edge: {"kind": "initCaretaker", "iid", "cid"} | {"kind": "caretakerWorker", "cid", "wid", "stage"}
  | {"kind": "workerRepo", "wid", "repo"}.
* Effect: {"kind": "homeView", "cards": [Card...]} | {"kind": "graphView", "edges": [Edge...]}
  | {"kind": "notFound", "iid": Nat}.

Theorems (plain words):
* home_card_has_exact_five_fields: every Home card shown is a row of exactly five cells, and
  its attention is calm exactly when its blocked count is zero.
* graph_three_hop_topology_complete: the graph of an initiative has the Initiative->Caretaker
  edge and, for every worker, both the Caretaker->Worker+Stage and the Worker->Repo edge.
* ui_is_pure_projection: a UI action never changes the model, and the Home view is exactly
  the cards projected from the model.
-/

namespace FleetCommandFsm.CanonicalViewModel

inductive Repo where
  | webApp | apiCore | dataPipe
  deriving DecidableEq, Repr

inductive Stage where
  | queued | running | blocked | done
  deriving DecidableEq, Repr

structure Worker where
  wid : Nat
  stage : Stage
  repo : Repo
  deriving DecidableEq, Repr

structure Initiative where
  iid : Nat
  cid : Nat
  workers : List Worker
  deriving DecidableEq, Repr

structure Model where
  initiatives : List Initiative
  deriving DecidableEq, Repr

inductive View where
  | home | graph
  deriving DecidableEq, Repr

structure Ui where
  view : View
  focus : Option Nat
  deriving DecidableEq, Repr

structure State where
  model : Model
  ui : Ui
  deriving DecidableEq, Repr

inductive Attention where
  | calm | needsYou
  deriving DecidableEq, Repr

structure Card where
  iid : Nat
  workers : Nat
  blocked : Nat
  done : Nat
  attention : Attention
  deriving DecidableEq, Repr

inductive Cell where
  | num (n : Nat)
  | att (a : Attention)
  deriving DecidableEq, Repr

inductive Edge where
  | initCaretaker (iid : Nat) (cid : Nat)
  | caretakerWorker (cid : Nat) (wid : Nat) (stage : Stage)
  | workerRepo (wid : Nat) (repo : Repo)
  deriving DecidableEq, Repr

inductive Action where
  | showHome
  | showGraph (iid : Nat)
  | load (model : Model)
  deriving DecidableEq, Repr

inductive Effect where
  | homeView (cards : List Card)
  | graphView (edges : List Edge)
  | notFound (iid : Nat)
  deriving DecidableEq, Repr

def blockedCount (ws : List Worker) : Nat :=
  (ws.filter (fun w => decide (w.stage = Stage.blocked))).length

def doneCount (ws : List Worker) : Nat :=
  (ws.filter (fun w => decide (w.stage = Stage.done))).length

/-- The Home card of an initiative: calm exactly when no worker is blocked. -/
def card (x : Initiative) : Card :=
  { iid := x.iid, workers := x.workers.length, blocked := blockedCount x.workers,
    done := doneCount x.workers,
    attention := if blockedCount x.workers = 0 then Attention.calm else Attention.needsYou }

/-- The five cells of a card, in display order. -/
def cardRow (c : Card) : List Cell :=
  [Cell.num c.iid, Cell.num c.workers, Cell.num c.blocked, Cell.num c.done, Cell.att c.attention]

def home (m : Model) : List Card := m.initiatives.map card

/-- Per worker: the Caretaker->Worker+Stage edge, then the Worker->Repo edge. -/
def workerEdges (c : Nat) : List Worker -> List Edge
  | [] => []
  | w :: ws => Edge.caretakerWorker c w.wid w.stage :: Edge.workerRepo w.wid w.repo :: workerEdges c ws

def graphEdges (x : Initiative) : List Edge :=
  Edge.initCaretaker x.iid x.cid :: workerEdges x.cid x.workers

def findInit (iid : Nat) : List Initiative -> Option Initiative
  | [] => none
  | x :: xs => if x.iid = iid then some x else findInit iid xs

def step (s : State) : Action -> Prod State (List Effect)
  | .showHome => ({ s with ui := { view := View.home, focus := none } }, [.homeView (home s.model)])
  | .showGraph i =>
    match findInit i s.model.initiatives with
    | none => (s, [.notFound i])
    | some x => ({ s with ui := { view := View.graph, focus := some i } }, [.graphView (graphEdges x)])
  | .load m => ({ model := m, ui := { view := View.home, focus := none } }, [.homeView (home m)])

structure Vector where
  id : String
  initial : State
  action : Action
  state : State
  effects : List Effect

def checkVector (v : Vector) : Bool :=
  decide (step v.initial v.action = (v.state, v.effects))

def vectors : List Vector := [
  { id := "CanonicalViewModel-001", initial := { model := { initiatives := [] }, ui := { view := .home, focus := none } },
    action := (.showHome),
    state := { model := { initiatives := [] }, ui := { view := .home, focus := none } },
    effects := [.homeView []] },
  { id := "CanonicalViewModel-002", initial := { model := { initiatives := [{ iid := 1, cid := 101, workers := [{ wid := 1, stage := .running, repo := .webApp }, { wid := 2, stage := .done, repo := .apiCore }] }] }, ui := { view := .home, focus := none } },
    action := (.showHome),
    state := { model := { initiatives := [{ iid := 1, cid := 101, workers := [{ wid := 1, stage := .running, repo := .webApp }, { wid := 2, stage := .done, repo := .apiCore }] }] }, ui := { view := .home, focus := none } },
    effects := [.homeView [{ iid := 1, workers := 2, blocked := 0, done := 1, attention := .calm }]] },
  { id := "CanonicalViewModel-003", initial := { model := { initiatives := [{ iid := 1, cid := 101, workers := [{ wid := 1, stage := .blocked, repo := .webApp }] }] }, ui := { view := .home, focus := none } },
    action := (.showHome),
    state := { model := { initiatives := [{ iid := 1, cid := 101, workers := [{ wid := 1, stage := .blocked, repo := .webApp }] }] }, ui := { view := .home, focus := none } },
    effects := [.homeView [{ iid := 1, workers := 1, blocked := 1, done := 0, attention := .needsYou }]] },
  { id := "CanonicalViewModel-004", initial := { model := { initiatives := [{ iid := 1, cid := 101, workers := [{ wid := 1, stage := .running, repo := .webApp }, { wid := 2, stage := .queued, repo := .apiCore }] }, { iid := 2, cid := 102, workers := [{ wid := 3, stage := .blocked, repo := .dataPipe }, { wid := 4, stage := .done, repo := .dataPipe }, { wid := 5, stage := .blocked, repo := .webApp }] }] }, ui := { view := .home, focus := none } },
    action := (.showHome),
    state := { model := { initiatives := [{ iid := 1, cid := 101, workers := [{ wid := 1, stage := .running, repo := .webApp }, { wid := 2, stage := .queued, repo := .apiCore }] }, { iid := 2, cid := 102, workers := [{ wid := 3, stage := .blocked, repo := .dataPipe }, { wid := 4, stage := .done, repo := .dataPipe }, { wid := 5, stage := .blocked, repo := .webApp }] }] }, ui := { view := .home, focus := none } },
    effects := [.homeView [{ iid := 1, workers := 2, blocked := 0, done := 0, attention := .calm }, { iid := 2, workers := 3, blocked := 2, done := 1, attention := .needsYou }]] },
  { id := "CanonicalViewModel-005", initial := { model := { initiatives := [{ iid := 3, cid := 103, workers := [] }] }, ui := { view := .home, focus := none } },
    action := (.showHome),
    state := { model := { initiatives := [{ iid := 3, cid := 103, workers := [] }] }, ui := { view := .home, focus := none } },
    effects := [.homeView [{ iid := 3, workers := 0, blocked := 0, done := 0, attention := .calm }]] },
  { id := "CanonicalViewModel-006", initial := { model := { initiatives := [{ iid := 4, cid := 104, workers := [{ wid := 6, stage := .done, repo := .webApp }] }] }, ui := { view := .home, focus := none } },
    action := (.showHome),
    state := { model := { initiatives := [{ iid := 4, cid := 104, workers := [{ wid := 6, stage := .done, repo := .webApp }] }] }, ui := { view := .home, focus := none } },
    effects := [.homeView [{ iid := 4, workers := 1, blocked := 0, done := 1, attention := .calm }]] },
  { id := "CanonicalViewModel-007", initial := { model := { initiatives := [{ iid := 1, cid := 101, workers := [{ wid := 1, stage := .running, repo := .webApp }, { wid := 2, stage := .queued, repo := .apiCore }] }, { iid := 2, cid := 102, workers := [{ wid := 3, stage := .blocked, repo := .dataPipe }, { wid := 4, stage := .done, repo := .dataPipe }, { wid := 5, stage := .blocked, repo := .webApp }] }, { iid := 3, cid := 103, workers := [] }, { iid := 4, cid := 104, workers := [{ wid := 6, stage := .done, repo := .webApp }] }] }, ui := { view := .home, focus := none } },
    action := (.showHome),
    state := { model := { initiatives := [{ iid := 1, cid := 101, workers := [{ wid := 1, stage := .running, repo := .webApp }, { wid := 2, stage := .queued, repo := .apiCore }] }, { iid := 2, cid := 102, workers := [{ wid := 3, stage := .blocked, repo := .dataPipe }, { wid := 4, stage := .done, repo := .dataPipe }, { wid := 5, stage := .blocked, repo := .webApp }] }, { iid := 3, cid := 103, workers := [] }, { iid := 4, cid := 104, workers := [{ wid := 6, stage := .done, repo := .webApp }] }] }, ui := { view := .home, focus := none } },
    effects := [.homeView [{ iid := 1, workers := 2, blocked := 0, done := 0, attention := .calm }, { iid := 2, workers := 3, blocked := 2, done := 1, attention := .needsYou }, { iid := 3, workers := 0, blocked := 0, done := 0, attention := .calm }, { iid := 4, workers := 1, blocked := 0, done := 1, attention := .calm }]] },
  { id := "CanonicalViewModel-008", initial := { model := { initiatives := [{ iid := 1, cid := 101, workers := [{ wid := 1, stage := .running, repo := .webApp }, { wid := 2, stage := .queued, repo := .apiCore }] }, { iid := 2, cid := 102, workers := [{ wid := 3, stage := .blocked, repo := .dataPipe }, { wid := 4, stage := .done, repo := .dataPipe }, { wid := 5, stage := .blocked, repo := .webApp }] }] }, ui := { view := .graph, focus := (some 2) } },
    action := (.showHome),
    state := { model := { initiatives := [{ iid := 1, cid := 101, workers := [{ wid := 1, stage := .running, repo := .webApp }, { wid := 2, stage := .queued, repo := .apiCore }] }, { iid := 2, cid := 102, workers := [{ wid := 3, stage := .blocked, repo := .dataPipe }, { wid := 4, stage := .done, repo := .dataPipe }, { wid := 5, stage := .blocked, repo := .webApp }] }] }, ui := { view := .home, focus := none } },
    effects := [.homeView [{ iid := 1, workers := 2, blocked := 0, done := 0, attention := .calm }, { iid := 2, workers := 3, blocked := 2, done := 1, attention := .needsYou }]] },
  { id := "CanonicalViewModel-009", initial := { model := { initiatives := [{ iid := 1, cid := 101, workers := [{ wid := 1, stage := .running, repo := .webApp }, { wid := 2, stage := .done, repo := .apiCore }] }] }, ui := { view := .graph, focus := (some 1) } },
    action := (.showHome),
    state := { model := { initiatives := [{ iid := 1, cid := 101, workers := [{ wid := 1, stage := .running, repo := .webApp }, { wid := 2, stage := .done, repo := .apiCore }] }] }, ui := { view := .home, focus := none } },
    effects := [.homeView [{ iid := 1, workers := 2, blocked := 0, done := 1, attention := .calm }]] },
  { id := "CanonicalViewModel-010", initial := { model := { initiatives := [{ iid := 1, cid := 101, workers := [{ wid := 1, stage := .running, repo := .webApp }, { wid := 2, stage := .queued, repo := .apiCore }] }, { iid := 2, cid := 102, workers := [{ wid := 3, stage := .blocked, repo := .dataPipe }, { wid := 4, stage := .done, repo := .dataPipe }, { wid := 5, stage := .blocked, repo := .webApp }] }] }, ui := { view := .home, focus := none } },
    action := (.showHome),
    state := { model := { initiatives := [{ iid := 1, cid := 101, workers := [{ wid := 1, stage := .running, repo := .webApp }, { wid := 2, stage := .queued, repo := .apiCore }] }, { iid := 2, cid := 102, workers := [{ wid := 3, stage := .blocked, repo := .dataPipe }, { wid := 4, stage := .done, repo := .dataPipe }, { wid := 5, stage := .blocked, repo := .webApp }] }] }, ui := { view := .home, focus := none } },
    effects := [.homeView [{ iid := 1, workers := 2, blocked := 0, done := 0, attention := .calm }, { iid := 2, workers := 3, blocked := 2, done := 1, attention := .needsYou }]] },
  { id := "CanonicalViewModel-011", initial := { model := { initiatives := [{ iid := 1, cid := 101, workers := [{ wid := 1, stage := .running, repo := .webApp }, { wid := 2, stage := .done, repo := .apiCore }] }] }, ui := { view := .home, focus := none } },
    action := (.showGraph 1),
    state := { model := { initiatives := [{ iid := 1, cid := 101, workers := [{ wid := 1, stage := .running, repo := .webApp }, { wid := 2, stage := .done, repo := .apiCore }] }] }, ui := { view := .graph, focus := (some 1) } },
    effects := [.graphView [.initCaretaker 1 101, .caretakerWorker 101 1 .running, .workerRepo 1 .webApp, .caretakerWorker 101 2 .done, .workerRepo 2 .apiCore]] },
  { id := "CanonicalViewModel-012", initial := { model := { initiatives := [{ iid := 1, cid := 101, workers := [{ wid := 1, stage := .blocked, repo := .webApp }] }] }, ui := { view := .home, focus := none } },
    action := (.showGraph 1),
    state := { model := { initiatives := [{ iid := 1, cid := 101, workers := [{ wid := 1, stage := .blocked, repo := .webApp }] }] }, ui := { view := .graph, focus := (some 1) } },
    effects := [.graphView [.initCaretaker 1 101, .caretakerWorker 101 1 .blocked, .workerRepo 1 .webApp]] },
  { id := "CanonicalViewModel-013", initial := { model := { initiatives := [{ iid := 1, cid := 101, workers := [{ wid := 1, stage := .running, repo := .webApp }, { wid := 2, stage := .queued, repo := .apiCore }] }, { iid := 2, cid := 102, workers := [{ wid := 3, stage := .blocked, repo := .dataPipe }, { wid := 4, stage := .done, repo := .dataPipe }, { wid := 5, stage := .blocked, repo := .webApp }] }] }, ui := { view := .home, focus := none } },
    action := (.showGraph 1),
    state := { model := { initiatives := [{ iid := 1, cid := 101, workers := [{ wid := 1, stage := .running, repo := .webApp }, { wid := 2, stage := .queued, repo := .apiCore }] }, { iid := 2, cid := 102, workers := [{ wid := 3, stage := .blocked, repo := .dataPipe }, { wid := 4, stage := .done, repo := .dataPipe }, { wid := 5, stage := .blocked, repo := .webApp }] }] }, ui := { view := .graph, focus := (some 1) } },
    effects := [.graphView [.initCaretaker 1 101, .caretakerWorker 101 1 .running, .workerRepo 1 .webApp, .caretakerWorker 101 2 .queued, .workerRepo 2 .apiCore]] },
  { id := "CanonicalViewModel-014", initial := { model := { initiatives := [{ iid := 1, cid := 101, workers := [{ wid := 1, stage := .running, repo := .webApp }, { wid := 2, stage := .queued, repo := .apiCore }] }, { iid := 2, cid := 102, workers := [{ wid := 3, stage := .blocked, repo := .dataPipe }, { wid := 4, stage := .done, repo := .dataPipe }, { wid := 5, stage := .blocked, repo := .webApp }] }] }, ui := { view := .home, focus := none } },
    action := (.showGraph 2),
    state := { model := { initiatives := [{ iid := 1, cid := 101, workers := [{ wid := 1, stage := .running, repo := .webApp }, { wid := 2, stage := .queued, repo := .apiCore }] }, { iid := 2, cid := 102, workers := [{ wid := 3, stage := .blocked, repo := .dataPipe }, { wid := 4, stage := .done, repo := .dataPipe }, { wid := 5, stage := .blocked, repo := .webApp }] }] }, ui := { view := .graph, focus := (some 2) } },
    effects := [.graphView [.initCaretaker 2 102, .caretakerWorker 102 3 .blocked, .workerRepo 3 .dataPipe, .caretakerWorker 102 4 .done, .workerRepo 4 .dataPipe, .caretakerWorker 102 5 .blocked, .workerRepo 5 .webApp]] },
  { id := "CanonicalViewModel-015", initial := { model := { initiatives := [{ iid := 3, cid := 103, workers := [] }] }, ui := { view := .home, focus := none } },
    action := (.showGraph 3),
    state := { model := { initiatives := [{ iid := 3, cid := 103, workers := [] }] }, ui := { view := .graph, focus := (some 3) } },
    effects := [.graphView [.initCaretaker 3 103]] },
  { id := "CanonicalViewModel-016", initial := { model := { initiatives := [{ iid := 4, cid := 104, workers := [{ wid := 6, stage := .done, repo := .webApp }] }] }, ui := { view := .home, focus := none } },
    action := (.showGraph 4),
    state := { model := { initiatives := [{ iid := 4, cid := 104, workers := [{ wid := 6, stage := .done, repo := .webApp }] }] }, ui := { view := .graph, focus := (some 4) } },
    effects := [.graphView [.initCaretaker 4 104, .caretakerWorker 104 6 .done, .workerRepo 6 .webApp]] },
  { id := "CanonicalViewModel-017", initial := { model := { initiatives := [{ iid := 1, cid := 101, workers := [{ wid := 1, stage := .running, repo := .webApp }, { wid := 2, stage := .queued, repo := .apiCore }] }, { iid := 2, cid := 102, workers := [{ wid := 3, stage := .blocked, repo := .dataPipe }, { wid := 4, stage := .done, repo := .dataPipe }, { wid := 5, stage := .blocked, repo := .webApp }] }] }, ui := { view := .home, focus := none } },
    action := (.showGraph 9),
    state := { model := { initiatives := [{ iid := 1, cid := 101, workers := [{ wid := 1, stage := .running, repo := .webApp }, { wid := 2, stage := .queued, repo := .apiCore }] }, { iid := 2, cid := 102, workers := [{ wid := 3, stage := .blocked, repo := .dataPipe }, { wid := 4, stage := .done, repo := .dataPipe }, { wid := 5, stage := .blocked, repo := .webApp }] }] }, ui := { view := .home, focus := none } },
    effects := [.notFound 9] },
  { id := "CanonicalViewModel-018", initial := { model := { initiatives := [] }, ui := { view := .home, focus := none } },
    action := (.showGraph 1),
    state := { model := { initiatives := [] }, ui := { view := .home, focus := none } },
    effects := [.notFound 1] },
  { id := "CanonicalViewModel-019", initial := { model := { initiatives := [{ iid := 1, cid := 101, workers := [{ wid := 1, stage := .running, repo := .webApp }, { wid := 2, stage := .queued, repo := .apiCore }] }, { iid := 2, cid := 102, workers := [{ wid := 3, stage := .blocked, repo := .dataPipe }, { wid := 4, stage := .done, repo := .dataPipe }, { wid := 5, stage := .blocked, repo := .webApp }] }] }, ui := { view := .graph, focus := (some 1) } },
    action := (.showGraph 9),
    state := { model := { initiatives := [{ iid := 1, cid := 101, workers := [{ wid := 1, stage := .running, repo := .webApp }, { wid := 2, stage := .queued, repo := .apiCore }] }, { iid := 2, cid := 102, workers := [{ wid := 3, stage := .blocked, repo := .dataPipe }, { wid := 4, stage := .done, repo := .dataPipe }, { wid := 5, stage := .blocked, repo := .webApp }] }] }, ui := { view := .graph, focus := (some 1) } },
    effects := [.notFound 9] },
  { id := "CanonicalViewModel-020", initial := { model := { initiatives := [{ iid := 1, cid := 101, workers := [{ wid := 1, stage := .running, repo := .webApp }, { wid := 2, stage := .queued, repo := .apiCore }] }, { iid := 2, cid := 102, workers := [{ wid := 3, stage := .blocked, repo := .dataPipe }, { wid := 4, stage := .done, repo := .dataPipe }, { wid := 5, stage := .blocked, repo := .webApp }] }] }, ui := { view := .graph, focus := (some 1) } },
    action := (.showGraph 2),
    state := { model := { initiatives := [{ iid := 1, cid := 101, workers := [{ wid := 1, stage := .running, repo := .webApp }, { wid := 2, stage := .queued, repo := .apiCore }] }, { iid := 2, cid := 102, workers := [{ wid := 3, stage := .blocked, repo := .dataPipe }, { wid := 4, stage := .done, repo := .dataPipe }, { wid := 5, stage := .blocked, repo := .webApp }] }] }, ui := { view := .graph, focus := (some 2) } },
    effects := [.graphView [.initCaretaker 2 102, .caretakerWorker 102 3 .blocked, .workerRepo 3 .dataPipe, .caretakerWorker 102 4 .done, .workerRepo 4 .dataPipe, .caretakerWorker 102 5 .blocked, .workerRepo 5 .webApp]] },
  { id := "CanonicalViewModel-021", initial := { model := { initiatives := [{ iid := 1, cid := 101, workers := [{ wid := 1, stage := .running, repo := .webApp }, { wid := 2, stage := .done, repo := .apiCore }] }] }, ui := { view := .graph, focus := (some 1) } },
    action := (.showGraph 1),
    state := { model := { initiatives := [{ iid := 1, cid := 101, workers := [{ wid := 1, stage := .running, repo := .webApp }, { wid := 2, stage := .done, repo := .apiCore }] }] }, ui := { view := .graph, focus := (some 1) } },
    effects := [.graphView [.initCaretaker 1 101, .caretakerWorker 101 1 .running, .workerRepo 1 .webApp, .caretakerWorker 101 2 .done, .workerRepo 2 .apiCore]] },
  { id := "CanonicalViewModel-022", initial := { model := { initiatives := [] }, ui := { view := .home, focus := none } },
    action := (.load { initiatives := [{ iid := 1, cid := 101, workers := [{ wid := 1, stage := .running, repo := .webApp }, { wid := 2, stage := .done, repo := .apiCore }] }] }),
    state := { model := { initiatives := [{ iid := 1, cid := 101, workers := [{ wid := 1, stage := .running, repo := .webApp }, { wid := 2, stage := .done, repo := .apiCore }] }] }, ui := { view := .home, focus := none } },
    effects := [.homeView [{ iid := 1, workers := 2, blocked := 0, done := 1, attention := .calm }]] },
  { id := "CanonicalViewModel-023", initial := { model := { initiatives := [{ iid := 1, cid := 101, workers := [{ wid := 1, stage := .running, repo := .webApp }, { wid := 2, stage := .done, repo := .apiCore }] }] }, ui := { view := .graph, focus := (some 1) } },
    action := (.load { initiatives := [{ iid := 1, cid := 101, workers := [{ wid := 1, stage := .running, repo := .webApp }, { wid := 2, stage := .queued, repo := .apiCore }] }, { iid := 2, cid := 102, workers := [{ wid := 3, stage := .blocked, repo := .dataPipe }, { wid := 4, stage := .done, repo := .dataPipe }, { wid := 5, stage := .blocked, repo := .webApp }] }] }),
    state := { model := { initiatives := [{ iid := 1, cid := 101, workers := [{ wid := 1, stage := .running, repo := .webApp }, { wid := 2, stage := .queued, repo := .apiCore }] }, { iid := 2, cid := 102, workers := [{ wid := 3, stage := .blocked, repo := .dataPipe }, { wid := 4, stage := .done, repo := .dataPipe }, { wid := 5, stage := .blocked, repo := .webApp }] }] }, ui := { view := .home, focus := none } },
    effects := [.homeView [{ iid := 1, workers := 2, blocked := 0, done := 0, attention := .calm }, { iid := 2, workers := 3, blocked := 2, done := 1, attention := .needsYou }]] },
  { id := "CanonicalViewModel-024", initial := { model := { initiatives := [{ iid := 1, cid := 101, workers := [{ wid := 1, stage := .running, repo := .webApp }, { wid := 2, stage := .queued, repo := .apiCore }] }, { iid := 2, cid := 102, workers := [{ wid := 3, stage := .blocked, repo := .dataPipe }, { wid := 4, stage := .done, repo := .dataPipe }, { wid := 5, stage := .blocked, repo := .webApp }] }] }, ui := { view := .home, focus := none } },
    action := (.load { initiatives := [] }),
    state := { model := { initiatives := [] }, ui := { view := .home, focus := none } },
    effects := [.homeView []] },
  { id := "CanonicalViewModel-025", initial := { model := { initiatives := [{ iid := 1, cid := 101, workers := [{ wid := 1, stage := .running, repo := .webApp }, { wid := 2, stage := .queued, repo := .apiCore }] }, { iid := 2, cid := 102, workers := [{ wid := 3, stage := .blocked, repo := .dataPipe }, { wid := 4, stage := .done, repo := .dataPipe }, { wid := 5, stage := .blocked, repo := .webApp }] }] }, ui := { view := .graph, focus := (some 2) } },
    action := (.load { initiatives := [{ iid := 1, cid := 101, workers := [{ wid := 1, stage := .blocked, repo := .webApp }] }] }),
    state := { model := { initiatives := [{ iid := 1, cid := 101, workers := [{ wid := 1, stage := .blocked, repo := .webApp }] }] }, ui := { view := .home, focus := none } },
    effects := [.homeView [{ iid := 1, workers := 1, blocked := 1, done := 0, attention := .needsYou }]] },
  { id := "CanonicalViewModel-026", initial := { model := { initiatives := [{ iid := 1, cid := 101, workers := [{ wid := 1, stage := .running, repo := .webApp }, { wid := 2, stage := .done, repo := .apiCore }] }] }, ui := { view := .home, focus := none } },
    action := (.load { initiatives := [{ iid := 1, cid := 101, workers := [{ wid := 1, stage := .running, repo := .webApp }, { wid := 2, stage := .queued, repo := .apiCore }] }, { iid := 2, cid := 102, workers := [{ wid := 3, stage := .blocked, repo := .dataPipe }, { wid := 4, stage := .done, repo := .dataPipe }, { wid := 5, stage := .blocked, repo := .webApp }] }, { iid := 5, cid := 105, workers := [{ wid := 7, stage := .queued, repo := .apiCore }, { wid := 8, stage := .running, repo := .dataPipe }, { wid := 9, stage := .done, repo := .webApp }] }] }),
    state := { model := { initiatives := [{ iid := 1, cid := 101, workers := [{ wid := 1, stage := .running, repo := .webApp }, { wid := 2, stage := .queued, repo := .apiCore }] }, { iid := 2, cid := 102, workers := [{ wid := 3, stage := .blocked, repo := .dataPipe }, { wid := 4, stage := .done, repo := .dataPipe }, { wid := 5, stage := .blocked, repo := .webApp }] }, { iid := 5, cid := 105, workers := [{ wid := 7, stage := .queued, repo := .apiCore }, { wid := 8, stage := .running, repo := .dataPipe }, { wid := 9, stage := .done, repo := .webApp }] }] }, ui := { view := .home, focus := none } },
    effects := [.homeView [{ iid := 1, workers := 2, blocked := 0, done := 0, attention := .calm }, { iid := 2, workers := 3, blocked := 2, done := 1, attention := .needsYou }, { iid := 5, workers := 3, blocked := 0, done := 1, attention := .calm }]] },
  { id := "CanonicalViewModel-027", initial := { model := { initiatives := [{ iid := 1, cid := 101, workers := [{ wid := 1, stage := .running, repo := .webApp }, { wid := 2, stage := .queued, repo := .apiCore }] }, { iid := 2, cid := 102, workers := [{ wid := 3, stage := .blocked, repo := .dataPipe }, { wid := 4, stage := .done, repo := .dataPipe }, { wid := 5, stage := .blocked, repo := .webApp }] }] }, ui := { view := .home, focus := none } },
    action := (.load { initiatives := [{ iid := 1, cid := 101, workers := [{ wid := 1, stage := .running, repo := .webApp }, { wid := 2, stage := .queued, repo := .apiCore }] }, { iid := 2, cid := 102, workers := [{ wid := 3, stage := .blocked, repo := .dataPipe }, { wid := 4, stage := .done, repo := .dataPipe }, { wid := 5, stage := .blocked, repo := .webApp }] }] }),
    state := { model := { initiatives := [{ iid := 1, cid := 101, workers := [{ wid := 1, stage := .running, repo := .webApp }, { wid := 2, stage := .queued, repo := .apiCore }] }, { iid := 2, cid := 102, workers := [{ wid := 3, stage := .blocked, repo := .dataPipe }, { wid := 4, stage := .done, repo := .dataPipe }, { wid := 5, stage := .blocked, repo := .webApp }] }] }, ui := { view := .home, focus := none } },
    effects := [.homeView [{ iid := 1, workers := 2, blocked := 0, done := 0, attention := .calm }, { iid := 2, workers := 3, blocked := 2, done := 1, attention := .needsYou }]] },
  { id := "CanonicalViewModel-028", initial := { model := { initiatives := [{ iid := 1, cid := 101, workers := [{ wid := 1, stage := .running, repo := .webApp }, { wid := 2, stage := .queued, repo := .apiCore }] }, { iid := 2, cid := 102, workers := [{ wid := 3, stage := .blocked, repo := .dataPipe }, { wid := 4, stage := .done, repo := .dataPipe }, { wid := 5, stage := .blocked, repo := .webApp }] }, { iid := 5, cid := 105, workers := [{ wid := 7, stage := .queued, repo := .apiCore }, { wid := 8, stage := .running, repo := .dataPipe }, { wid := 9, stage := .done, repo := .webApp }] }] }, ui := { view := .home, focus := none } },
    action := (.showGraph 5),
    state := { model := { initiatives := [{ iid := 1, cid := 101, workers := [{ wid := 1, stage := .running, repo := .webApp }, { wid := 2, stage := .queued, repo := .apiCore }] }, { iid := 2, cid := 102, workers := [{ wid := 3, stage := .blocked, repo := .dataPipe }, { wid := 4, stage := .done, repo := .dataPipe }, { wid := 5, stage := .blocked, repo := .webApp }] }, { iid := 5, cid := 105, workers := [{ wid := 7, stage := .queued, repo := .apiCore }, { wid := 8, stage := .running, repo := .dataPipe }, { wid := 9, stage := .done, repo := .webApp }] }] }, ui := { view := .graph, focus := (some 5) } },
    effects := [.graphView [.initCaretaker 5 105, .caretakerWorker 105 7 .queued, .workerRepo 7 .apiCore, .caretakerWorker 105 8 .running, .workerRepo 8 .dataPipe, .caretakerWorker 105 9 .done, .workerRepo 9 .webApp]] },
  { id := "CanonicalViewModel-029", initial := { model := { initiatives := [{ iid := 1, cid := 101, workers := [{ wid := 1, stage := .running, repo := .webApp }, { wid := 2, stage := .queued, repo := .apiCore }] }, { iid := 2, cid := 102, workers := [{ wid := 3, stage := .blocked, repo := .dataPipe }, { wid := 4, stage := .done, repo := .dataPipe }, { wid := 5, stage := .blocked, repo := .webApp }] }, { iid := 5, cid := 105, workers := [{ wid := 7, stage := .queued, repo := .apiCore }, { wid := 8, stage := .running, repo := .dataPipe }, { wid := 9, stage := .done, repo := .webApp }] }] }, ui := { view := .home, focus := none } },
    action := (.showGraph 1),
    state := { model := { initiatives := [{ iid := 1, cid := 101, workers := [{ wid := 1, stage := .running, repo := .webApp }, { wid := 2, stage := .queued, repo := .apiCore }] }, { iid := 2, cid := 102, workers := [{ wid := 3, stage := .blocked, repo := .dataPipe }, { wid := 4, stage := .done, repo := .dataPipe }, { wid := 5, stage := .blocked, repo := .webApp }] }, { iid := 5, cid := 105, workers := [{ wid := 7, stage := .queued, repo := .apiCore }, { wid := 8, stage := .running, repo := .dataPipe }, { wid := 9, stage := .done, repo := .webApp }] }] }, ui := { view := .graph, focus := (some 1) } },
    effects := [.graphView [.initCaretaker 1 101, .caretakerWorker 101 1 .running, .workerRepo 1 .webApp, .caretakerWorker 101 2 .queued, .workerRepo 2 .apiCore]] },
  { id := "CanonicalViewModel-030", initial := { model := { initiatives := [{ iid := 1, cid := 101, workers := [{ wid := 1, stage := .running, repo := .webApp }, { wid := 2, stage := .queued, repo := .apiCore }] }, { iid := 2, cid := 102, workers := [{ wid := 3, stage := .blocked, repo := .dataPipe }, { wid := 4, stage := .done, repo := .dataPipe }, { wid := 5, stage := .blocked, repo := .webApp }] }, { iid := 5, cid := 105, workers := [{ wid := 7, stage := .queued, repo := .apiCore }, { wid := 8, stage := .running, repo := .dataPipe }, { wid := 9, stage := .done, repo := .webApp }] }] }, ui := { view := .graph, focus := (some 5) } },
    action := (.showHome),
    state := { model := { initiatives := [{ iid := 1, cid := 101, workers := [{ wid := 1, stage := .running, repo := .webApp }, { wid := 2, stage := .queued, repo := .apiCore }] }, { iid := 2, cid := 102, workers := [{ wid := 3, stage := .blocked, repo := .dataPipe }, { wid := 4, stage := .done, repo := .dataPipe }, { wid := 5, stage := .blocked, repo := .webApp }] }, { iid := 5, cid := 105, workers := [{ wid := 7, stage := .queued, repo := .apiCore }, { wid := 8, stage := .running, repo := .dataPipe }, { wid := 9, stage := .done, repo := .webApp }] }] }, ui := { view := .home, focus := none } },
    effects := [.homeView [{ iid := 1, workers := 2, blocked := 0, done := 0, attention := .calm }, { iid := 2, workers := 3, blocked := 2, done := 1, attention := .needsYou }, { iid := 5, workers := 3, blocked := 0, done := 1, attention := .calm }]] },
  { id := "CanonicalViewModel-031", initial := { model := { initiatives := [{ iid := 1, cid := 101, workers := [{ wid := 1, stage := .running, repo := .webApp }, { wid := 2, stage := .queued, repo := .apiCore }] }, { iid := 2, cid := 102, workers := [{ wid := 3, stage := .blocked, repo := .dataPipe }, { wid := 4, stage := .done, repo := .dataPipe }, { wid := 5, stage := .blocked, repo := .webApp }] }, { iid := 5, cid := 105, workers := [{ wid := 7, stage := .queued, repo := .apiCore }, { wid := 8, stage := .running, repo := .dataPipe }, { wid := 9, stage := .done, repo := .webApp }] }] }, ui := { view := .home, focus := none } },
    action := (.showGraph 2),
    state := { model := { initiatives := [{ iid := 1, cid := 101, workers := [{ wid := 1, stage := .running, repo := .webApp }, { wid := 2, stage := .queued, repo := .apiCore }] }, { iid := 2, cid := 102, workers := [{ wid := 3, stage := .blocked, repo := .dataPipe }, { wid := 4, stage := .done, repo := .dataPipe }, { wid := 5, stage := .blocked, repo := .webApp }] }, { iid := 5, cid := 105, workers := [{ wid := 7, stage := .queued, repo := .apiCore }, { wid := 8, stage := .running, repo := .dataPipe }, { wid := 9, stage := .done, repo := .webApp }] }] }, ui := { view := .graph, focus := (some 2) } },
    effects := [.graphView [.initCaretaker 2 102, .caretakerWorker 102 3 .blocked, .workerRepo 3 .dataPipe, .caretakerWorker 102 4 .done, .workerRepo 4 .dataPipe, .caretakerWorker 102 5 .blocked, .workerRepo 5 .webApp]] },
  { id := "CanonicalViewModel-032", initial := { model := { initiatives := [{ iid := 1, cid := 101, workers := [{ wid := 1, stage := .running, repo := .webApp }, { wid := 2, stage := .queued, repo := .apiCore }] }, { iid := 2, cid := 102, workers := [{ wid := 3, stage := .blocked, repo := .dataPipe }, { wid := 4, stage := .done, repo := .dataPipe }, { wid := 5, stage := .blocked, repo := .webApp }] }] }, ui := { view := .home, focus := none } },
    action := (.load { initiatives := [{ iid := 3, cid := 103, workers := [] }] }),
    state := { model := { initiatives := [{ iid := 3, cid := 103, workers := [] }] }, ui := { view := .home, focus := none } },
    effects := [.homeView [{ iid := 3, workers := 0, blocked := 0, done := 0, attention := .calm }]] },
  { id := "CanonicalViewModel-033", initial := { model := { initiatives := [{ iid := 3, cid := 103, workers := [] }] }, ui := { view := .graph, focus := (some 3) } },
    action := (.showHome),
    state := { model := { initiatives := [{ iid := 3, cid := 103, workers := [] }] }, ui := { view := .home, focus := none } },
    effects := [.homeView [{ iid := 3, workers := 0, blocked := 0, done := 0, attention := .calm }]] },
  { id := "CanonicalViewModel-034", initial := { model := { initiatives := [{ iid := 3, cid := 103, workers := [] }] }, ui := { view := .home, focus := none } },
    action := (.showGraph 4),
    state := { model := { initiatives := [{ iid := 3, cid := 103, workers := [] }] }, ui := { view := .home, focus := none } },
    effects := [.notFound 4] },
  { id := "CanonicalViewModel-035", initial := { model := { initiatives := [{ iid := 1, cid := 101, workers := [{ wid := 1, stage := .running, repo := .webApp }, { wid := 2, stage := .queued, repo := .apiCore }] }, { iid := 2, cid := 102, workers := [{ wid := 3, stage := .blocked, repo := .dataPipe }, { wid := 4, stage := .done, repo := .dataPipe }, { wid := 5, stage := .blocked, repo := .webApp }] }, { iid := 3, cid := 103, workers := [] }, { iid := 4, cid := 104, workers := [{ wid := 6, stage := .done, repo := .webApp }] }] }, ui := { view := .home, focus := none } },
    action := (.showGraph 4),
    state := { model := { initiatives := [{ iid := 1, cid := 101, workers := [{ wid := 1, stage := .running, repo := .webApp }, { wid := 2, stage := .queued, repo := .apiCore }] }, { iid := 2, cid := 102, workers := [{ wid := 3, stage := .blocked, repo := .dataPipe }, { wid := 4, stage := .done, repo := .dataPipe }, { wid := 5, stage := .blocked, repo := .webApp }] }, { iid := 3, cid := 103, workers := [] }, { iid := 4, cid := 104, workers := [{ wid := 6, stage := .done, repo := .webApp }] }] }, ui := { view := .graph, focus := (some 4) } },
    effects := [.graphView [.initCaretaker 4 104, .caretakerWorker 104 6 .done, .workerRepo 6 .webApp]] }
]

def hasEdge (e : Edge) : List Edge -> Bool
  | [] => false
  | d :: ds => decide (d = e) || hasEdge e ds

def hasWorker (w : Worker) : List Worker -> Bool
  | [] => false
  | d :: ds => decide (d = w) || hasWorker w ds

/-- A card passes when it is five cells and its attention is calm exactly when nothing is blocked. -/
def cardOk (c : Card) : Bool :=
  (cardRow c).length == 5 && (decide (c.attention = Attention.calm) == decide (c.blocked = 0))

theorem vectors_count : vectors.length = 35 := by decide

theorem vectors_hold : vectors.all checkVector = true := by decide

theorem card_ok (x : Initiative) : cardOk (card x) = true := by
  by_cases h : blockedCount x.workers = 0 <;> simp [cardOk, cardRow, card, h]

theorem cards_all_ok (xs : List Initiative) : (xs.map card).all cardOk = true := by
  induction xs with
  | nil => rfl
  | cons x xs ih => simp [ih, card_ok x]

/-- Every Home card is a row of exactly five cells; calm exactly when nothing is blocked. -/
theorem home_card_has_exact_five_fields (m : Model) : (home m).all cardOk = true :=
  cards_all_ok m.initiatives

/-- A worker present in the list has both of its edges in the edge list built for the list. -/
theorem workerEdges_complete (c : Nat) (w : Worker) : forall ws : List Worker,
    hasWorker w ws = true ->
    hasEdge (Edge.caretakerWorker c w.wid w.stage) (workerEdges c ws) = true /\
    hasEdge (Edge.workerRepo w.wid w.repo) (workerEdges c ws) = true := by
  intro ws
  induction ws with
  | nil => intro h; simp [hasWorker] at h
  | cons v vs ih =>
    intro h
    by_cases e : v = w
    . subst e
      simp [workerEdges, hasEdge]
    . have h2 : hasWorker w vs = true := by
        simp [hasWorker, e] at h
        exact h
      have a := ih h2
      simp [workerEdges, hasEdge, a.1, a.2]

/-- The graph has the Initiative->Caretaker edge and both edges of every worker. -/
theorem graph_three_hop_topology_complete (x : Initiative) :
    hasEdge (Edge.initCaretaker x.iid x.cid) (graphEdges x) = true /\
    forall w : Worker, hasWorker w x.workers = true ->
      hasEdge (Edge.caretakerWorker x.cid w.wid w.stage) (graphEdges x) = true /\
      hasEdge (Edge.workerRepo w.wid w.repo) (graphEdges x) = true := by
  refine And.intro (by simp [graphEdges, hasEdge]) ?_
  intro w hw
  have h := workerEdges_complete x.cid w x.workers hw
  simp [graphEdges, hasEdge, h.1, h.2]

/-- A UI action never changes the model; the Home view is the projection of the model. -/
theorem ui_is_pure_projection (s : State) :
    (forall a : Action, (forall m : Model, Not (a = Action.load m)) -> (step s a).1.model = s.model) /\
    (step s Action.showHome).2 = [Effect.homeView (home s.model)] := by
  refine And.intro ?_ rfl
  intro a
  cases a with
  | showHome => intro _; rfl
  | showGraph i =>
    intro _
    unfold step
    split <;> rfl
  | load m => intro h; exact absurd rfl (h m)

end FleetCommandFsm.CanonicalViewModel
