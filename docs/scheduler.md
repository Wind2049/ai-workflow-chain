# Portable task coordinator: advisory scheduling only

This pure local planner converts a caller's explicit task, seat, permission and
resource snapshots into deterministic **advice**. It does not create tasks,
claim resources, start attempts, authenticate permissions, store tokens,
invoke providers or accept terminal evidence.

## Run the example

Python 3.10+, standard library only, from the repository root:

```sh
python3 -B -m workflow.scheduler < examples/scheduler.json
```

Expected: `PLAN_ONLY`, draft-a and notes selected; draft-b conflicts on the
foreground resource, review waits for draft-a to be independently accepted.
The bounded UTF-8 JSON stdin uses fictional names. Nothing is written or sent.

## Contract

| Component | Input | Result / refusal |
|---|---|---|
| Tasks | Unique keys, kind, integer priority, opaque resource labels and predecessor keys | Sort by priority then key; all required predecessors must be accepted; dependency cycles and missing keys refused |
| Seats | Name, adapter label, declared capabilities and shared resources | Eligible routes only; include unique reserved seat resource |
| Permission decisions | Exact task + seat + adapter with explicit true/false | Missing or conflicting decisions do not select a route; caller-supplied booleans are **not authorization** |
| Snapshot | Each listed task's actual state and resource-to-owner mapping | Unknown and received tasks cannot be selected; incomplete active task/seat locks refuse |
| Output | Plan and refusal reasons | Always advisory; no claim token, transport or terminal receipt |

The scheduler uses a deterministic greedy algorithm, not globally optimal
matching. Shared resources need consistent opaque IDs. The `seat:` namespace
is generated internally and is reserved. A resource-to-owner snapshot is not
a reservation. The existing live Workflow authorization, capability, budget,
approved Skill, adapter binding and resource ownership checks must run in the
host before any action. Do not treat a selected route as a new permission, a
fresh quota observation or a completed task.

This candidate intentionally adds **no** generic dispatch API, Ledger wrapper,
provider endpoint or token-handling interface. It does not replace the public
Agent Receipt Ledger. Existing original Workflow mock demonstrations remain
unchanged; a production transport must not be added until its actual
authorization, quota, identity and atomic lock gates are independently enforced.
No real cross-platform provider adapters, automatic credentials, quota probes,
billing, unattended execution or production performance claims are included.

## Tests

```sh
LEDGER_ROOT=/path/to/reviewed/ledger python3 -B -m unittest discover -s tests -v
```

This is the existing v0.1.0 dependency, not a newly copied or altered ledger.
The new integration tests use a dedicated temporary synthetic SQLite database
through the real dependency's CLI. They verify conflicting claims, independent
claims, retention of locks through a synthetic UNKNOWN and recovered original
run, independent synthetic proof and artifact acceptance, and claim release.
Two concurrent claimants also race for one resource and exactly one wins.
The scheduler itself does not execute those CLI calls; only the isolated test
fixture does. All provider calls remain zero. Security tests assert the new
module exposes no dispatch admission or Ledger bridge, including when an
input claims to be approved.
