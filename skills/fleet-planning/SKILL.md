---
name: fleet-planning
description: How to write a plan before work starts, check it, and get it challenged. Use when an ask, a work item or an epic needs a plan, when writing or revising the plan's scenarios, when a brief must link a plan, or when you review a plan.
---

# Planning

A plan says **what** the work must achieve and how anyone will know, never gratuitous **how**. It is written before
work starts, checked by a command, challenged by independent reviewers, and approved. Rules and checks: `docs/plan-template.md`.

## When a plan is required

Every worker assignment links one: `PLAN: <link>` in the brief, to its own plan or to a section of an ask's, epic's or
workspace's plan.
Who approves: a work item's plan, its orchestrator (the Chief of Staff if it touches a held-PR area); an ask's, the Chief of
Staff; an epic or workspace plan, the Chief of Staff, then the owner.

## One plan comment

A plan is one canonical comment, edited in place; every revision adds a new short receipt comment (what changed and why, two to four lines, with the new plan hash); a plan is never reposted as a second plan comment.

## The method, in order

1. **Done-when**: copy the ask's clauses, numbered `(1) ... (2) ...`. They are the authority; never reword them.
   A work item with no Done-when of its own takes the Done-when of its parent ask (its native sub-issue parent): `plan check` and the structure gate (G0a) read it there, and a Done-when the work item carries itself must still match exactly.
   A pull request that proves only some of a plan's scenarios puts `CLAIMS: S3 S4 S5` directly under its `PLAN:` line: the proof gate (G1) counts only those, the others stay claimed by the epic, and a claim naming an undeclared scenario is refused (the union of claims is enforced at the ask's last merge). So every per-pull-request scenario must be claimed by some pull request (else the last merge is refused; a `CU` waiver passes).
2. **Clauses to scenarios**: every clause needs a behaviour scenario (`S`); behaviour that must NOT change is a
   `U` scenario. Each has `covers` (`DW-n` or `PC-n`), `text` (Given/when/then), `proof` (`test | live | measure |
   screenshot | review`; `review` quotes text), `pass` (a concrete observable: a status, a number, a quoted value), `discriminates` (the wrong
   build that would FAIL it), `evaluator` (`ci | tester | reviewer | owner`, who records that proof), optionally
   `claim: epic` for what only an integrated head can prove (name the integration branch in the plan).
   **Owner evaluators are rare**: only where the owner's own eyes are the test, proved once with `claim: epic`; never for a routine PR.

   **Own measurement:** launch a tester of your lane (`--role tester --repo <the pull request's repo> --reports-to <you>`, headless) to re-measure and record; never record as yourself.
   An uncovered Done-when clause gets a new `S` scenario; never edit the clause.
3. **Constraints** (`PC-n`): what must hold and why (a shared contract, a security rule, a held path).
4. **Out of scope**, **areas touched**, **risks and rollback**, **open questions**, **size and
   tier**, and **the integration-branch decision** (stay on main, or `integration/<epic-slug>`).
   **Size** is a T-shirt in AGENT time, never human-days: S under 1 hour, M a few hours, L about a day, XL several days, each with what makes it that
   size. Never pick the smaller option when a larger one simplifies the system. Put `plan-format: 2` and a `size:` line in the plan; `plan check` flags a missing size and days for work under L (a light plan may carry `size: S`).

## Rehearse before approval

A code change gets a no-commit rehearsal pod first: see `docs/plan-template.md` and `fleet-switchboard rehearse -h`.

## Check it

`fleet-switchboard plan check <owner/repo#N> [--ask <owner/repo#N>] [--json]` prints `PASS` or `FAIL`, one defect per line,
and the plan hash (editing anything changes it). Before sending a draft, run `plan check --file <plan> --done-when <the
issue's Done-when>` (`## Intent` before `Done when:`, which may be a numbered list; format 2: `clauses:`, `scenarios:` yaml blocks) and fix every defect.

## The form

**An issue body** (outcome, Done-when, link to the
detail) plus **one detail comment** whose first line is a heading containing `Plan (scenarios)`: the plan text and the
`scenarios:` yaml block. One plan per ask; sections for work items.

## Challenge it

A `plan review` command launches read-only reviewers and records their verdicts (not built yet: ask the Chief of Staff). The tier is computed from the ask or epic, not the item. Up to three rounds; a standing objection then goes to the Chief of Staff, then the owner.

## What the reviewers attack

- **Requirements and coverage**: a Done-when clause with no scenario; vague words; a missing unchanged-behaviour scenario.
- **Scenario adversary**: a bad build that passes every scenario; an undecidable pass rule; an evaluator who cannot record the proof.
- **Risk and security**: no rollback or half-applied state; a contract change; a held-PR area; a forgeable verdict.
- **Scope and what-not-how**: a step that dictates the design; no out-of-scope; creep; overlap with another plan.
- **Cost and sequencing**: a smaller plan with the same Done-when; order and parallelism; an unwarranted branch.
- **The owner's view**: would the owner be surprised; does it solve the asked problem.

## Good and bad

Good, for Done-when (1) "a project with no agents lists none, and after commissioning lists exactly one":

```yaml
scenarios:
  - id: S1
    covers: DW-1
    text: Given a project with no agents, when an owner commissions one, then it is listed
    proof: test
    pass: the list call returns status 200 and exactly 1 agent named "alpha"
    discriminates: a build that creates nothing returns an empty list and fails this
    evaluator: ci
  - id: U1
    covers: PC-1
    text: Existing projects are listed exactly as before this change
    proof: test
    pass: the list output is byte-identical to the stored fixture
    discriminates: a change in ordering or fields shows as a diff against the fixture
    evaluator: ci
```

the input is missing, corrupt or unreadable: the output says so and the last good output is kept

Bad: `pass: works`, `discriminates: a wrong build would fail this`, "add a `commission()` method" (how).

## Wordings `plan check` accepts

- every declared `DW`/`PC` is covered by a scenario;
- `discriminates` names a concrete wrong build (a stub that returns an empty list);
- `pass` has an observable number or status (`exit status is 0`);
- the declared clauses joined equal the ask's Done-when;
- check a slice with `--ask <its own work item>`.

## After the plan

The worker proves each scenario with `fleet-switchboard prove S1 --pr <pr>
--evidence <link-or-what-you-ran>`, an evaluator records `verdict`, and `fleet-switchboard gates <pr>` shows what is open.
Order does not matter: a coder's only extra step is `prove`. The Chief of Staff may waive a hotfix, logged; the plan is then due within a day.
`CARRIES: #N`: see plan-template.
A launch arms a checkpoint and an overdue wake: a cloud launch without CHECKPOINT line or flags gets the default 25m/40m.
A builder told to run the guard set runs `tools/guard-set --run`.
Apply an approved plan edit with `fleet-switchboard plan apply` (see plan-template).

## Lean-first for stateful work

Stateful work (a lifecycle, protocol, custody of a resource, or UI state with transitions) is Lean-first by default: its
plan carries a `## Lean FSM` section or one `Lean exemption:` line with the reason (pure wiring, infrastructure
configuration, one-line fixes and stateless UI, docs or refactors are exempt by default; any honest exemption is accepted).
The Phase 0 exit gate is a Lean model with zero `sorry`, zero `admit`, zero custom `axiom` and zero warnings, plus exported,
checked-in golden vectors; Phase 1 and later must pass a vector-parity test. Limit: Lean compiles today only in the
repository CI job `fsm-proofs`; Floor workers cannot compile Lean. The full rule is in
[docs/plan-template.md](../../docs/plan-template.md#lean-first-for-stateful-work-default).
