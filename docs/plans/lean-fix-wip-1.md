# Lean fix WIP 1

date: 2026-12-15
base: 601b169d

Round-1 land of attempt D (E1-E4 applied blind) failed. The patch is saved below so the next attempt starts from it.

## Remaining compiler errors

```
error: FleetCommandFsm/CanonicalViewModel.lean:379:14: `simp` made no progress
warning: FleetKitFsm/InitiativeFsm.lean:168:8: declaration uses `sorry`
warning: FleetKitFsm/InitiativeFsm.lean:176:8: declaration uses `sorry`
warning: FleetKitFsm/InitiativeFsm.lean:187:8: declaration uses `sorry`
warning: FleetKitFsm/InitiativeFsm.lean:196:8: declaration uses `sorry`
warning: FleetKitFsm/InitiativeFsm.lean:207:8: declaration uses `sorry`
warning: FleetKitFsm/InitiativeFsm.lean:215:8: declaration uses `sorry`
warning: FleetKitFsm/InitiativeFsm.lean:225:8: declaration uses `sorry`
error: FleetCommandFsm/ScopedCosThread.lean:231:38: unsolved goals
case none
s : State
i e : Nat
      | none => (s, [Effect.refused Refusal.unknownDraft])
      | some val => (s, [Effect.refused Refusal.threadBound])).fst =
    s

case some
s : State
i e : Nat
val✝ : Draft
      | none => (s, [Effect.refused Refusal.unknownDraft])
      | some val => (s, [Effect.refused Refusal.threadBound])).fst =
    s
Some required targets logged failures:
- FleetCommandFsm.DecisionCustody
- FleetCommandFsm.DispatchQueue
- FleetCommandFsm.CanonicalViewModel
- FleetCommandFsm.ScopedCosThread
error: build failed
```

Note: the log shown lists DecisionCustody and DispatchQueue as failed targets but printed no error line for them ([cut]). The Json adapters, Rpc and Services edits (E1, E2) raised no error in the shown log.

## Patch

```diff
diff --git a/fsm/FleetCommandFsm/CanonicalViewModel.lean b/fsm/FleetCommandFsm/CanonicalViewModel.lean
index 8eda98d2..604faf54 100644
--- a/fsm/FleetCommandFsm/CanonicalViewModel.lean
+++ b/fsm/FleetCommandFsm/CanonicalViewModel.lean
@@ -376,7 +376,7 @@ theorem ui_is_pure_projection (s : State) :
   | showGraph i =>
     intro _
     unfold step
-    split <;> rfl
+    split <;> simp
   | load m => intro h; exact absurd rfl (h m)
 
 end FleetCommandFsm.CanonicalViewModel
diff --git a/fsm/FleetCommandFsm/ScopedCosThread.lean b/fsm/FleetCommandFsm/ScopedCosThread.lean
index 6ff1ce50..fc5830c7 100644
--- a/fsm/FleetCommandFsm/ScopedCosThread.lean
+++ b/fsm/FleetCommandFsm/ScopedCosThread.lean
@@ -230,6 +230,6 @@ theorem vectors_count : vectors.length = 30 := by decide
 theorem thread_bound_to_single_entity (s : State) (i e : Nat) :
     (step s (.retarget i e)).1 = s := by
   unfold step
-  cases findDraft s i <;> rfl
+  cases findDraft s i <;> simp
 
 end FleetCommandFsm.ScopedCosThread
diff --git a/fsm/FleetKernel/Json/CanonicalViewModel.lean b/fsm/FleetKernel/Json/CanonicalViewModel.lean
index 2fe9e63e..35bc4454 100644
--- a/fsm/FleetKernel/Json/CanonicalViewModel.lean
+++ b/fsm/FleetKernel/Json/CanonicalViewModel.lean
@@ -14,7 +14,7 @@ open FleetCommandFsm.CanonicalViewModel
 
 def objFields (j : Json) : Except String (List (String × Json)) :=
   match j with
-  | Json.obj kvs => .ok (kvs.fold (fun acc k v => acc ++ [(k, v)]) [])
+  | Json.obj kvs => .ok (kvs.toList.foldl (fun acc (k, v) => acc ++ [(k, v)]) [])
   | _ => .error "expected an object"
 
 def onlyKeys (j : Json) (allowed : List String) : Except String Unit := do
diff --git a/fsm/FleetKernel/Json/CompletedLedger.lean b/fsm/FleetKernel/Json/CompletedLedger.lean
index 4a89792a..487e71a2 100644
--- a/fsm/FleetKernel/Json/CompletedLedger.lean
+++ b/fsm/FleetKernel/Json/CompletedLedger.lean
@@ -19,7 +19,7 @@ open FleetCommandFsm.CompletedLedger
 
 def objFields (j : Json) : Except String (List (String × Json)) :=
   match j with
-  | Json.obj kvs => .ok (kvs.fold (fun acc k v => acc ++ [(k, v)]) [])
+  | Json.obj kvs => .ok (kvs.toList.foldl (fun acc (k, v) => acc ++ [(k, v)]) [])
   | _ => .error "expected an object"
 
 def onlyKeys (j : Json) (allowed : List String) : Except String Unit := do
@@ -80,7 +80,7 @@ def decodeState (j : Json) : Except String State := do
 
 def encodeState (s : State) : Json :=
   Json.mkObj [("ledger", Json.arr (s.ledger.map encodeEntry).toArray),
-              ("live", Json.arr (s.live.map (fun n => Json.num n)).toArray)]
+              ("live", Json.arr (List.foldr (fun (n : Nat) (acc : List Json) => Json.num n :: acc) [] s.live).toArray)]
 
 def decodeAction (j : Json) : Except String Action := do
   let kind ← strField j "kind"
@@ -106,7 +106,7 @@ def idEffect (k : String) (i : Nat) : Json :=
   Json.mkObj [("id", Json.num i), ("kind", Json.str k)]
 
 def idsEffect (k : String) (ids : List Nat) : Json :=
-  Json.mkObj [("ids", Json.arr (ids.map (fun n => Json.num n)).toArray), ("kind", Json.str k)]
+  Json.mkObj [("ids", Json.arr (List.foldr (fun (n : Nat) (acc : List Json) => Json.num n :: acc) [] ids).toArray), ("kind", Json.str k)]
 
 def encodeEffect : Effect → Json
   | .appended i => idEffect "appended" i
diff --git a/fsm/FleetKernel/Json/DecisionCustody.lean b/fsm/FleetKernel/Json/DecisionCustody.lean
index daf6042b..9fbae467 100644
--- a/fsm/FleetKernel/Json/DecisionCustody.lean
+++ b/fsm/FleetKernel/Json/DecisionCustody.lean
@@ -17,7 +17,7 @@ open FleetCommandFsm.DecisionCustody
 
 def objFields (j : Json) : Except String (List (String × Json)) :=
   match j with
-  | Json.obj kvs => .ok (kvs.fold (fun acc k v => acc ++ [(k, v)]) [])
+  | Json.obj kvs => .ok (kvs.toList.foldl (fun acc (k, v) => acc ++ [(k, v)]) [])
   | _ => .error "expected an object"
 
 def onlyKeys (j : Json) (allowed : List String) : Except String Unit := do
diff --git a/fsm/FleetKernel/Json/DispatchQueue.lean b/fsm/FleetKernel/Json/DispatchQueue.lean
index 1c0d112a..9735e766 100644
--- a/fsm/FleetKernel/Json/DispatchQueue.lean
+++ b/fsm/FleetKernel/Json/DispatchQueue.lean
@@ -13,7 +13,7 @@ open FleetCommandFsm.DispatchQueue
 
 def objFields (j : Json) : Except String (List (String × Json)) :=
   match j with
-  | Json.obj kvs => .ok (kvs.fold (fun acc k v => acc ++ [(k, v)]) [])
+  | Json.obj kvs => .ok (kvs.toList.foldl (fun acc (k, v) => acc ++ [(k, v)]) [])
   | _ => .error "expected an object"
 
 def onlyKeys (j : Json) (allowed : List String) : Except String Unit := do
@@ -73,7 +73,7 @@ def decodeState (j : Json) : Except String State := do
 
 def encodeState (s : State) : Json :=
   Json.mkObj [("queue", Json.arr (s.queue.map encodeItem).toArray),
-              ("seen", Json.arr (s.seen.map (fun n => Json.num n)).toArray)]
+              ("seen", Json.arr (List.foldr (fun (n : Nat) (acc : List Json) => Json.num n :: acc) [] s.seen).toArray)]
 
 def decodeAction (j : Json) : Except String Action := do
   let kind ← strField j "kind"
diff --git a/fsm/FleetKernel/Json/FleetLiveness.lean b/fsm/FleetKernel/Json/FleetLiveness.lean
index 73cae8f3..726d12a6 100644
--- a/fsm/FleetKernel/Json/FleetLiveness.lean
+++ b/fsm/FleetKernel/Json/FleetLiveness.lean
@@ -16,7 +16,7 @@ open FleetCommandFsm.FleetLiveness
 
 def objFields (j : Json) : Except String (List (String × Json)) :=
   match j with
-  | Json.obj kvs => .ok (kvs.fold (fun acc k v => acc ++ [(k, v)]) [])
+  | Json.obj kvs => .ok (kvs.toList.foldl (fun acc (k, v) => acc ++ [(k, v)]) [])
   | _ => .error "expected an object"
 
 def onlyKeys (j : Json) (allowed : List String) : Except String Unit := do
diff --git a/fsm/FleetKernel/Json/InitiativeFsm.lean b/fsm/FleetKernel/Json/InitiativeFsm.lean
index 6e8e4d19..da5bd09a 100644
--- a/fsm/FleetKernel/Json/InitiativeFsm.lean
+++ b/fsm/FleetKernel/Json/InitiativeFsm.lean
@@ -22,7 +22,7 @@ open FleetKitFsm.InitiativeFsm
 
 def objFields (j : Json) : Except String (List (String × Json)) :=
   match j with
-  | Json.obj kvs => .ok (kvs.fold (fun acc k v => acc ++ [(k, v)]) [])
+  | Json.obj kvs => .ok (kvs.toList.foldl (fun acc (k, v) => acc ++ [(k, v)]) [])
   | _ => .error "expected an object"
 
 def onlyKeys (j : Json) (allowed : List String) : Except String Unit := do
diff --git a/fsm/FleetKernel/Json/InitiativeLifecycle.lean b/fsm/FleetKernel/Json/InitiativeLifecycle.lean
index 3a4a3914..29789173 100644
--- a/fsm/FleetKernel/Json/InitiativeLifecycle.lean
+++ b/fsm/FleetKernel/Json/InitiativeLifecycle.lean
@@ -16,7 +16,7 @@ open FleetCommandFsm.InitiativeLifecycle
 
 def objFields (j : Json) : Except String (List (String × Json)) :=
   match j with
-  | Json.obj kvs => .ok (kvs.fold (fun acc k v => acc ++ [(k, v)]) [])
+  | Json.obj kvs => .ok (kvs.toList.foldl (fun acc (k, v) => acc ++ [(k, v)]) [])
   | _ => .error "expected an object"
 
 def onlyKeys (j : Json) (allowed : List String) : Except String Unit := do
@@ -59,7 +59,7 @@ def natListField (j : Json) (k : String) : Except String (List Nat) := do
   decodeList (← field j k) decodeNat
 
 def encodeNats (xs : List Nat) : Json :=
-  Json.arr (xs.map (fun n => Json.num n)).toArray
+  Json.arr (List.foldr (fun (n : Nat) (acc : List Json) => Json.num n :: acc) [] xs).toArray
 
 -- Status is the exact lowercase string of the vectors.
 def decodeStatus (s : String) : Except String Status :=
diff --git a/fsm/FleetKernel/Json/InitiativeProgress.lean b/fsm/FleetKernel/Json/InitiativeProgress.lean
index 613184b2..1a0630c9 100644
--- a/fsm/FleetKernel/Json/InitiativeProgress.lean
+++ b/fsm/FleetKernel/Json/InitiativeProgress.lean
@@ -15,7 +15,7 @@ open FleetCommandFsm.InitiativeProgress
 
 def objFields (j : Json) : Except String (List (String × Json)) :=
   match j with
-  | Json.obj kvs => .ok (kvs.fold (fun acc k v => acc ++ [(k, v)]) [])
+  | Json.obj kvs => .ok (kvs.toList.foldl (fun acc (k, v) => acc ++ [(k, v)]) [])
   | _ => .error "expected an object"
 
 def onlyKeys (j : Json) (allowed : List String) : Except String Unit := do
diff --git a/fsm/FleetKernel/Json/ScopedCosThread.lean b/fsm/FleetKernel/Json/ScopedCosThread.lean
index ed206dcd..9aa22c6b 100644
--- a/fsm/FleetKernel/Json/ScopedCosThread.lean
+++ b/fsm/FleetKernel/Json/ScopedCosThread.lean
@@ -16,7 +16,7 @@ open FleetCommandFsm.ScopedCosThread
 
 def objFields (j : Json) : Except String (List (String × Json)) :=
   match j with
-  | Json.obj kvs => .ok (kvs.fold (fun acc k v => acc ++ [(k, v)]) [])
+  | Json.obj kvs => .ok (kvs.toList.foldl (fun acc (k, v) => acc ++ [(k, v)]) [])
   | _ => .error "expected an object"
 
 def onlyKeys (j : Json) (allowed : List String) : Except String Unit := do
diff --git a/fsm/FleetKernel/Rpc.lean b/fsm/FleetKernel/Rpc.lean
index 65c3be1e..a1fe973c 100644
--- a/fsm/FleetKernel/Rpc.lean
+++ b/fsm/FleetKernel/Rpc.lean
@@ -17,7 +17,7 @@ def version : String := "0.1.0"
 def canon : Json → Json
   | Json.arr xs => Json.arr (xs.map canon)
   | Json.obj kvs =>
-    let l := kvs.fold (fun acc k v => acc ++ [(k, canon v)]) ([] : List (String × Json))
+    let l := kvs.toList.foldl (fun acc (k, v) => acc ++ [(k, canon v)]) ([] : List (String × Json))
     let s := l.toArray.qsort (fun a b => a.1 < b.1)
     Json.mkObj s.toList
   | j => j
diff --git a/fsm/FleetKernel/Services.lean b/fsm/FleetKernel/Services.lean
index d08d0525..b3f9048f 100644
--- a/fsm/FleetKernel/Services.lean
+++ b/fsm/FleetKernel/Services.lean
@@ -203,7 +203,7 @@ def decodeOpenCounts (j : Json) : Except String (List (String × Nat)) :=
   match optField j "open_in_initiative" with
   | none => .ok []
   | some (Json.obj kvs) =>
-    kvs.fold (fun acc k v => do
+    kvs.toList.foldl (fun acc (k, v) => do
       let l ← acc
       match v.getNat? with
       | .ok n => return l ++ [(k, n)]
```

## How to resume

```
sed -n '/^```diff$/,/^```$/p' docs/plans/lean-fix-wip-1.md | sed '1d;$d' | git apply
```

Then fix the listed errors: `simp` made no progress at CanonicalViewModel.lean:379 (try `split <;> rfl` replaced by a `cases`/`simp [step]` proof), and the unsolved `match findDraft s i` goals in ScopedCosThread.lean:231 (use `split <;> rfl` or `simp [step]` after `unfold step`; the match is not reduced by `cases`, try `rcases h : findDraft s i <;> simp [h]`).
