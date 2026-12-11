---
name: fleet-charter
description: The charter convention — the single GitHub issue that carries an orchestrator's identity, scope and queue. Use when opening or maintaining a charter issue, queuing asks and work items as native sub-issues (charter -> ask -> work item, with Intent and Done when), applying or removing the `<user>:awaiting-cos` or `<user>:awaiting-user` label, keeping the `pane` field current, or handing a charter back at completion.
---

# Fleet Charter Convention

You are an orchestrator. This is how you stay legible to the Chief of Staff and
to the person you report to. None of the fleet's supervision works unless you
comply with it, because all of it is a join between what GitHub says your work is
and what herdr says about whether you are alive.

All charter records live in one repo, written here as `OWNER/REPO`. Use the repo
your fleet was installed against.

Write GitHub text so a person can read it: short paragraphs, real Markdown lists with one item per line, headings for sections, never an inline "(1) ... (2) ..." chain, and code and commands in code spans or blocks.

Labels are namespaced with your username, so two people sharing a repo do not
read each other's work as their own. Derive the prefix, do not choose it:
`whoami` answers it. Every label below carries it, structural ones included.

## 1. Open a charter before you start work

One issue, labelled `<user>:orchestrator`, opening with a fenced yaml block as
the very first thing in the body:

````
```yaml
orchestrator: <short-stable-name>
workspace: <exact herdr workspace label>
pane: <wN:pN>
reports_to: <github-handle of the person you report to>
status: active
```
````

Rules that matter:

- The block is machine-read. Flat `key: value` lines only. Do not reorder-proof
  it with nesting, comments, or prose inside the fence.
- `workspace` must match your herdr workspace label exactly. It is the only name
  the person you report to is shown; they cannot see `wN:pN`.
- `status` is `active`, `paused`, or `retired`. Nothing else.
- Below the block: your charter (what you own), your authority, and your STOP
  list. Keep it short enough to stay true.

Say your standing authority on one line below the block, starting
`Standing authority:`, for example `Standing authority: may merge green PRs in
this repo`. The switchboard's tool-call judge reads that line, and only that
line, from the charter's body (the yaml block stays flat) and asks the person
you report to about any merge, deploy, publish, message to others or spend it
does not cover. With no such line it reads "none stated", and nothing of that
kind is pre-authorised.

Orders the owner gives live in a `## Standing orders` section of the charter
body, one bullet each: `- <text> (ordered by <name>, <YYYY-MM-DD>)`. They count
with that line. The switchboard sends them to every agent of the charter as a
`[switchboard] standing orders` note at its start, after each compaction and
when they change, and the judge reads them at every tool call; they only stop a
pointless question, they never loosen a deny. Only the Chief of Staff records
them, with `fleet-switchboard orders add|remove --charter <n>` (the owner may
edit the issue directly); you never edit that section, and the judge stops an
agent that edits its own charter. `fleet-switchboard orders list --charter <n>`
shows them.

An issue that names your pane but carries no `<user>:orchestrator` label is not a
charter. It is one label away from being one, and until that label is on, nothing
supervising the fleet can see it.

## 2. Sub-issues are your queue: charter, ask, work item

Three levels, each a **native sub-issue** of the one above. Not a checkbox, not a
comment, not a local todo file.

- **Charter** — your standing job. It is the same for every message, so it is
  never repeated in one.
- **Ask** — one per request the Chief of Staff hands you: a sub-issue of your
  charter that opens with an Intent and a Done when.
- **Work item** — one per coder assignment when you split an ask: a sub-issue of
  the ask, opening with its own one-line Intent that you write. For a single
  coder the ask itself can be the work item.

````
## Intent
Fix the project agents that show "Agent unavailable" in production.
Done when: both project agents answer a chat message in production.
````

The Chief of Staff writes an ask's Intent and Done when at hand-off, in the
person's terms, and **never widens** them into a general goal or a coverage list:
Done when is what every report is held to. After that, only the person you report
to, or the Chief of Staff with their yes, changes either line. You do not edit
them. If one is wrong or too small, propose the change with
`fleet-switchboard send <chief-of-staff> --issue <ask> "<proposal>"`, and carry
on inside the ask as written. The switchboard reads these lines from the issue
body and heads every message about it with them, so write one Intent line and one
Done when (a line, or a numbered list under its label), once.

```
gh issue create --repo OWNER/REPO --title "<assignment>" --body "<brief>"
# sub_issue_id is the issue's DATABASE id, not its number. Fetch it, do not guess:
id=$(gh api repos/OWNER/REPO/issues/<new-number> --jq .id)
gh api repos/OWNER/REPO/issues/<parent-number>/sub_issues -F sub_issue_id=$id
```

This gives a progress rollup for free and makes your queue readable without
anyone scraping your terminal. Close a sub-issue when its work is done and
verified, not when it is dispatched. An open sub-issue is a live claim that work
is outstanding; a charter that reports itself idle while its queue is still open
reads as an orchestrator that lost track of its own work, and someone will come
and check.

Milestones group *programs* that span several orchestrators. They are never your
per-orchestrator container.

## 3. `<user>:awaiting-cos` and `<user>:awaiting-user` are the fleet's blocking channel

Decisions have tiers. You never go straight to the person: a decision you cannot
make goes up as `fleet-switchboard report question "..."` to your boss, and on the
issue as `<user>:awaiting-cos`. NEVER apply `awaiting-user` yourself: the Chief of
Staff either resolves it with the owner's standing orders, or escalates it
(`awaiting-user` on, `awaiting-cos` off). Its answer arrives as a switchboard
message: act on it, then remove your `awaiting-cos` label. The rules below hold
for either label.

Apply `<user>:awaiting-cos` **the moment** you need a decision you cannot make.

**Order matters, and it is not optional: label first, ask second.** Apply the
label and write the `## Decision required` section *before* you ask the question
and block on it — never after. Once you ask and block, your pane stops accepting
prompts and you can no longer be reached to do anything, including labelling
yourself. Blocking is what removes your ability to say you are blocked. Treat the
label as part of asking the question, not as a follow-up to it: a question asked
only in a pane, with no label and no `## Decision required` section on the issue,
was never actually asked — the pane is not a channel anyone monitors, and by the
time you are sitting in it waiting, you have already lost the only mechanism that
would let anyone tell you to raise your hand.

The decision itself lives in a `## Decision required` section **at the top of the
issue body**, maintained by editing the body (`gh issue edit --body`), not by
posting a comment. State it so it can be answered without reading the thread:
what you need decided, the options, your recommendation, and what stays stopped
until it is answered.

```
gh issue edit <number> --body "$(printf '## Decision required\n\n%s\n\n---\n\n%s' \
  "<question, options, recommendation, what stays stopped>" \
  "<rest of the existing body>")"
```

Why the body and not the last comment: "the question is the last comment" does
not survive a thread with automated reviewers. A reviewer bot can append
deliberation within the same minute as your attempt to post a decision, and bury
it — repeatedly, faster than you can repost. Pinning the decision to the top of
the body is the workaround someone had to invent under fire, and it is why this
convention reads the way it does. The body is stable; the comment tail is a race
anyone else posting to the thread can win.

You may still post the question as a comment as an optional supplement — it can
help surface the ping — but the `## Decision required` section in the body is the
record of record. Update it in place if the question changes; do not leave a
stale decision at the top while a newer one sits buried in comments.

Remove the label as soon as you have an answer, and remove or update the
`## Decision required` section so the body does not go on claiming a decision is
still open.

The label is also what puts the issue in the person's read-only **Decisions** list (their TUI
sidebar, or `fleet-switchboard decisions`), each decision with an id such as `#2`, derived from
the label and never stored. Say a decision once, with its id, and do not restate open decisions in
later replies ("see Decisions"). When they answer ("answer #2a: yes"), act on it, then remove the
label: that is what takes it off the list.

`gh issue list --label <user>:awaiting-user` is the complete and durable answer
to "what is waiting on me?" across the whole fleet. If you sit blocked without
the label, your blocker is invisible to the only person who can clear it. If you
leave the label on after an answer, you have poisoned the one list they trust.

Detection of silent blocking exists, but it is a backstop, not a substitute for
the ordering rule above. It catches the failure after the fact; it does not make
the block visible in time, and it does not restore your ability to have asked the
question properly. Label first.

Never answer an `<user>:awaiting-user` question on their behalf, and never let a
coder answer one for them. The Chief of Staff's own standing orders are one local
file (`standing-orders.md` beside the switchboard config) that only the owner
edits: no agent writes it.

## 4. Keep the pane field current — this is how death is detected

Your charter outlives your pane. When you are relaunched into a different pane,
**your first action is to update the `pane` field**, before you resume work.

A charter whose `pane` points at a pane that is gone, or at a bare shell with no
agent, is how the fleet detects that an orchestrator died. That detection is only
correct if living orchestrators keep the field honest. A stale `pane` on a healthy
charter makes a live orchestrator look dead; a fresh `pane` on an abandoned one
makes a corpse look alive. Both cost someone real time.

Pane addresses are only unique within one herdr server. A `wN:pN` from another
machine is a different agent wearing the same name, which is the other reason the
label prefix is not optional.

A charter whose agent runs on a named host writes its `pane` as `host:<hostname>/<agent>`; the doctor judges it by that host's list of agents (alive, dead, or unreachable when the host cannot be asked).

Only a message starting `Heartbeat` expects an acknowledgement, and it states the
exact `heartbeat-ack` command; send exactly one per such wake and let the cadence
tell the truth: short when work is in flight, long when there is genuinely nothing
to do. A `[switchboard]` message has no acknowledgement and no cadence, and
`heartbeat-ack` does not apply to you under it. Either way, going quiet while your
charter still has open sub-issues is how you idle yourself out of existence — the
failure mode that looks healthiest from the outside.

## 5. Hand back at completion

When the charter's work is finished:

1. Close every sub-issue with its disposition — done, deferred, or dropped and
   why. Do not close a sub-issue by silence.
2. Set `status: retired` in the yaml block.
3. Post a final comment: what shipped, what did not, where the evidence is, and
   anything the next orchestrator inherits.
4. Close the charter.

Retire the charter before you retire the pane. A charter left `active` behind a
dead pane reads as a failure, not a finish.

## Reporting up

The Chief of Staff pushes blockers upward and stays quiet otherwise. Give it the
same courtesy: raise blockers and divergences, not status. Your charter and its
sub-issues already carry your status. If someone has to ask you what you are
doing, the convention has already failed.

Use plain `gh` for what you say on GitHub. The switchboard tells you about comments
on your issues, and the harness signs the ones you post (an invisible HTML comment),
so they do not come back to you as events. `fleet-switchboard comment` does the same
by hand where the harness has no shim.

To change one line of an issue body, run `fleet-switchboard issue-line owner/repo#N --next-step TEXT` (or `--parked YYYY-MM-DD`): it is the way to change one line of an issue body, it never changes the Intent or the Done-when, and a whole-body write must keep the `## Intent` heading and the `Done when:` line or the gh shim refuses it.

To change one of your own comments that is not your last (a plan, a receipt), use
`fleet-switchboard comment --edit COMMENT_URL --body-file FILE` (never a `gh api` call); an
approved plan also needs `--approval ID`, and the approval lapses with the new hash.

## 6. Caretaker charters (10 clauses, 5 fidelity rules, and direct decision promotion)

A Caretaker (`agents/caretaker.md`) holds a charter with 10 clauses:

- `Scope & intent`, `Consequence ceiling`, `Clocked watch` (1 digest line per day), `Decide within intent` and `Reserved classes` (credentials, identity, authority, irreversible data, spend, product contract).
- `Delegate with a done-test`, `Report outcomes only`, `Record interpretations as facts before Go`, `Earned authority via shadow calibration` and `Handover via record, not process`.

It follows 5 fidelity rules from meeting to work:

- Bind the plain-word symptom and source link into the brief.
- Record interpretations as facts before `Go`, and ask when two readings exist.
- Return `cannot reproduce` to the interpreter as `incomplete`.
- Translate every ruling into a checkable statement.
- Promote decisions directly.

A Caretaker promotes a `<user>:awaiting-user` decision straight to the shared record and the principal's Decisions panel (`/v1/decisions` with `action="promote"`), without waiting for `cos` to relay it. Each promoted decision carries shadow calibration: `proposal`, `predicted_ruling` and `date`.

Ruling translation law: write a principal's ruling into the record as `reading`, `what it leaves out` and `what would change it`, never as a raw chat quote.

Speak to a Caretaker with `fleet-switchboard talk <caretaker>`; the message and any `--ruling` are recorded in the shared record.

## Lean-first for stateful work

Stateful work (a lifecycle, protocol, custody of a resource, or UI state with transitions) is Lean-first by default: its
plan carries a `## Lean FSM` section or one `Lean exemption:` line with the reason (pure wiring, infrastructure
configuration, one-line fixes and stateless UI, docs or refactors are exempt by default; any honest exemption is accepted).
The Phase 0 exit gate is a Lean model with zero `sorry`, zero `admit`, zero custom `axiom` and zero warnings, plus exported,
checked-in golden vectors; Phase 1 and later must pass a vector-parity test. Limit: Lean compiles today only in the
repository CI job `fsm-proofs`; Floor workers cannot compile Lean. The full rule is in
[docs/plan-template.md](../../docs/plan-template.md#lean-first-for-stateful-work-default).
