# General AI Workflow

> **v0.1 · Offline MVP.** A runnable, provider-neutral composition demo using the existing Agent Receipt Ledger. All provider inputs, quota evidence, output bytes and receipts in this demo are synthetic; no provider has been contacted. Live platform adapters, voice input, and unattended cross-platform execution are not implemented.

A separate [portable task coordinator](docs/scheduler.md) provides deterministic, **advisory-only** queue/seat/resource planning. It exposes no new dispatch, token or provider interface.

## Overview

**One spoken or written creative request, from approved intent to verified original-file archive.** The product goal is to carry an approved idea through resource selection, image generation, video generation, and verified original-file archiving without repeatedly retyping the full prompt. It supports individuals or teams using the AI services and included/free entitlements they already legitimately have.

The intended workflow loads the user's approved local Skill and project rules once: a stable structured prompt, reference-asset responsibilities, approved aesthetic/quality constraints, camera and format defaults. The model supplies only the shot-specific variation (action, scene, composition or dialogue, for example). A deterministic compiler/validator assembles the complete prompt each time, keeping the fixed fields immutable or requiring explicit re-approval for changes. In the intended live workflow, authorized provider-specific adapters, a quota planner and the existing receipt ledger coordinate work through one accepted attempt and SHA-verified retention of the original image or video. v0.1 demonstrates these contracts with an offline mock adapter and synthetic bytes, not live generation.

**Status:** existing local workflows have actually received generated originals and completed SHA-checked archiving; existing public prompt and ledger components and the local archive decision module have separate synthetic test evidence. The offline, synthetic portable composition is implemented; automated voice entry, cross-platform image/video adapters, live quota probes and unattended execution remain unimplemented. Almost hands-free is a target for previously authorized and demonstrably available paths only. Provider limits, foreground/UI exclusivity, user approvals and missing evidence can require human intervention. It does not create accounts, bypass quotas, solve authentication challenges, or run tasks merely to consume quota.

Existing components: [Agent Receipt Ledger](https://github.com/Wind2049/agent-receipt-ledger) handles task intent, locks and uncertain receipts; optional [Cinematic Prompt Contract](https://github.com/Wind2049/cinematic-prompt-contract) handles declared cinematic prompt constraints. Keep one composed public workflow project; do not duplicate these repositories.

## Demo and Quick Start

Python 3.10+ on POSIX; standard library only. Run this block from the directory where you want to clone the workflow. The demo and tests run only after the Agent Receipt Ledger checkout matches the pinned v0.1.0 release commit.

```sh
git clone https://github.com/Wind2049/ai-workflow-chain.git &&
cd ai-workflow-chain &&
git clone --branch v0.1.0 --depth 1 https://github.com/Wind2049/agent-receipt-ledger.git dependency-ledger &&
test "$(git -C dependency-ledger rev-parse HEAD)" = f96268f68b15770339b2ffcadfab9938c54cb944 &&
python3 -B -m workflow --fixture examples/demo.json --ledger-root dependency-ledger &&
LEDGER_ROOT="$PWD/dependency-ledger" python3 -B -m unittest discover -s tests -v
```

Observed output (selected fields from the actual CLI JSON):

```json
{"status":"ACCEPTED_FIXTURE","adapter_calls":1,"actual_provider_calls":0,"same_task_retry_refused":true,"next_competitor_claimed":true}
```
 The SHA256 refers to **108 bytes of synthetic text, not a generated image/video**. The demo deletes the temporary ledger and synthetic artifact afterward.

Negative demonstrations (exit 2):

```sh
python3 -B -m workflow --fixture examples/demo.json --ledger-root dependency-ledger --scenario unknown
python3 -B -m workflow --fixture examples/demo.json --ledger-root dependency-ledger --scenario tampered
```

Expected: UNKNOWN refuses repeat and competitor; tampered verifies no original and retains the received lock. Both report zero actual provider calls. The ledger dependency also has an independent synthetic demo, from its own directory:

```sh
python3 -B -m examples.demo
```

Observed output (local synthetic run, no provider calls):

```text
UNKNOWN: retry rejected; competing resource remains locked.
ACCEPTED: correlated synthetic terminal ACK, byte hash and reviewed evidence; next task can claim.
No provider requests made. All fixture data removed when demo exits.
```

The planner's *proposed* example is [examples/plan.json](examples/plan.json). For the full workflow, see the fictional [examples/creative-workflow.json](examples/creative-workflow.json): a voice transcript or typed request loads a fictional locked style/reference contract, varies only the action and shot, and derives a validated prompt before a budget-and-authorization-aware route recommendation. The expected acceptance and archive fields are examples, not actual provider receipts. The executable fixture is examples/demo.json; the conceptual example shows desired wider real-media fields that the offline MVP does not claim to implement.

## Interfaces and implementation boundary

| Boundary | Input types | Output / fallback |
|---|---|---|
| Voice/text intake and Skill (text fixture only) | request text/transcript, approved skill ID and revision, immutable reference roles and quality profile, shot-specific fields | structured brief, validation pass or missing/contradictory requirement; no automatic external data transfer |
| Prompt assembly (implemented fixture) | stable contract plus explicit per-shot delta | complete structured prompt and digest; no model re-authors locked blocks |
| Plan (implemented fixture) | task key, kind, estimate, opaque account and resource IDs; typed ledger state/locks; explicit authorization; fresh quota evidence and zero fee ceiling | single eligible mock route + reasons or `BLOCKED`; no write, claims or network; multi-provider ranking proposed |
| Claim/start/receipt (existing public ledger) | existing ledger documented API and independent provider evidence | existing state machine only; same task key, immutable intent, UNKNOWN retains locks |
| Provider adapter (mock only) | synthetic approval, exact task kind, fixture quota and fixed mock adapter | synthetic accepted/terminal/unknown; no provider endpoint or paid fallback |
| Archive planner (byte-check fixture only; pagination proposed) | synthetic in-memory bytes, declared SHA and explicit approval | verified synthetic bytes or refusal; live listing coverage/complete archive remains proposed |

The fixture tests explicit units, expiry and observation timestamp; live provider metadata adapters are not implemented. Missing authentication, unknown costs, stale evidence and uncertain previous submission default to blocked. Usage reset is re-observed, never inferred from a wall-clock crossing. A route is advice, not permission. Actual reservation of shared account quota and foreground resources must use the existing ledger atomically. Use a bounded conservative estimate; if units cannot be compared, do not combine them.

## Architecture

![General AI workflow architecture](docs/architecture.svg)

```mermaid
flowchart LR
  U[Voice or typed request] --> V[Approved workflow and Skill]
  V --> C[Fixed format and reference roles + shot delta]
  C --> P[Validate and compile prompt]
  P --> R[Capability and quota route advice]
  Q[Fresh authorization and free budget evidence] --> R
  R --> L[Existing Receipt Ledger]
  L --> A[Approved image or video adapter - one attempt]
  A --> E[Original receipt and output]
  E --> L
  E --> F[Original image/video archive - SHA and coverage]
  R -. blocked .-> B[Human authorization or next task]
  E -. ambiguous .-> X[UNKNOWN - retain locks]
```

## How it works

The diagram shows the target end-to-end workflow. The offline MVP verifies the fixed contract, quota rules, ledger transactions and byte-check steps with synthetic inputs; live requests and generated media remain future adapter work.

1. Accept an authorized spoken/typed request as text, resolve the workflow and exact approved Skill revision; validate project scope, reference duties, quality acceptance and canonical task key. Separate fixed contract fields from shot-specific variation and assemble one validated complete structured prompt; reject silent changes to the stable format, references or quality rules.
2. Read independently observed quota, expiry, provider ability, allowed automation method, cost cap, and occupancy. Compare units only where compatible. Score on useful task/ability/time, not on draining a benefit.
3. Ask the existing ledger for a unique claim of account-budget pool and any foreground/resource locks. Revalidate fresh evidence at actual dispatch; an advisory candidate alone cannot run.
4. Invoke the documented approved image/video provider once with the complete approved prompt and permitted references. Monitor the original ID without holding an unnecessary foreground seat. Persist original accepted/result evidence; never confuse acceptance with a finished artifact. Uncertain delivery stays locked; no retry by alternate model or account.
5. Receive the actual original media via the authorized platform, preserve bytes, verify file size and SHA, original run identity, format/quality and remote enumeration/time window coverage. Archive originals only when receipt/permission and original-file evidence agree; do not claim a visually valid result from file structure alone or an archive complete without coverage.
6. Release only verified resolved tasks; independent safe work may proceed. Keep private tokens/account data/private works outside logs, outputs, public examples and repo.

### Why these mechanisms matter

| Problem | Mechanism | Practical value |
|---|---|---|
| Repeating the full creative prompt for every shot invites drift | Keep the approved format, reference roles and quality fields stable; vary only the shot delta | A consistent reusable prompt structure and fewer unnecessary changes |
| An apparent free quota may be stale, exhausted, or in an incompatible unit | Reject missing approval, unverified zero-fee stop, stale observation, low validity and incompatible units | Prevent unproven or paid dispatch rather than assuming availability |
| A timeout can lead to duplicate media requests | Use a canonical task key, atomic resource locks and retained UNKNOWN state | Preserve the original attempt and allow independent work without blind resend |
| A completed request may not yield the correct original file | Correlate the receipt, verify approved bytes against SHA, and keep incomplete evidence locked | Distinguish actual recoverable output from a status message |

These are designed benefits, not measured time or cost savings. The supplied offline tests demonstrate the contract and failure behavior, not generation quality or live provider reliability.

## CLI parameters

`--fixture PATH` (required, JSON up to 64 KiB, fixture=true only), `--ledger-root PATH` (required reviewed checkout), `--scenario success|unknown|tampered` (default success); stdout JSON, exit 0 only for an accepted synthetic fixture; exit 2 for blocked, unknown or unverified cases. The plan is advisory until the existing ledger claims it, and the only adapter is the built-in mock-offline. Inputs that lack verified authorization, compatible units, a recent observation or five minutes of remaining validity fail closed.

### Read a blocked fixture result

The CLI returns exit 2 with a JSON `status` and, for a rejected fixture, a
`reason`. For the offline demo only, a quoted `"0"` in
`quota.fee_ceiling` is not the integer `0`. If the fixture represents
already verified synthetic zero-fee evidence, correcting that JSON type alone
removes this rejection; it does not establish a real free quota or authorize
any provider call.

| Reason | What to inspect before deciding whether to continue |
|---|---|
| `fixture_only`, `missing_contract`, `invalid_fixture` | Confirm a readable, correctly structured synthetic fixture within the 64 KiB limit; never relabel live inputs as a fixture. |
| `authorization_missing`, `skill_unapproved`, `task_not_queued` | Check the original approval, Skill revision and ledger state. Do not invent approval or reset a non-queued task. |
| `invalid_task_key`, `capability_mismatch`, `unsupported_adapter`, `locked_contract_invalid`, `reference_or_format_invalid`, `shot_delta_invalid`, `locked_quality_invalid`, `fixture_reference_only` | Compare the fixture with the documented contract and approved references. Correct only demonstrable input mistakes. |
| `zero_fee_unverified` | Requires synthetic source, integer zero fee ceiling and a true hard stop; unverifiable or nonzero cost stays blocked. |
| `free_quota_unknown_or_insufficient`, `invalid_timestamp`, `quota_stale`, `quota_expiring_or_expired` | Check actual evidence, units, limits and timestamp format. Missing, expired or insufficient evidence stays blocked; do not edit timestamps or quota to imply eligibility. |
| `archive_unverified` | Preserve the existing result; verify original bytes and review evidence. Do not manufacture a hash or submit again. |
| `ledger_dependency_missing`, `invalid_ledger_receipt`, `ledger_rejected_*`, `expected_duplicate_refusal_missing`, `fixture_or_ledger_error` | Inspect the pinned dependency and original receipt/state. An ambiguous outcome is not a safe retry. |

`UNKNOWN` and `RECEIVED_UNVERIFIED` keep the existing attempt locked. No
reason code is permission to dispatch, waive a cost limit, or retry an
uncertain result.

## Configuration, safety and trade-offs

- No credentials in configuration: opaque reference only, verified user-controlled worker injects a provider-specific secret if authorized.
- No account cycling, CAPTCHA bypass, scraping private/restricted pages, or circumventing subscription/provider limits. Browser routes are user-approved and serialized on one foreground; official API/CLI is preferred when actually permitted.
- Quota pooling, reset behavior, fees, authorization and rate limits are provider specific. No universal guarantee of free AI or unattended access.
- No blanket persistent vault access, no generic provider-secret reveal. Keep a human handoff for required login or permission.
- No new scheduler daemon or second ledger. Approval, real provider proof, and end-to-end tests are release prerequisites. Synthetic fixture is not proof that any provider adapter works.

## Verification, contributions and license

The local synthetic composition and its tests are reproducible. The included GitHub Actions workflow runs on pushes and pull requests; check the repository’s Actions tab for observed results. CI had not run on this public repository at the time these local results were recorded. No production or live adapter validation is claimed. Future contributions require exact test inputs/outputs, no sensitive user material, independently reviewing licensing and secrets, and real documentation of supported error behavior. MIT; see [LICENSE](LICENSE) and [NOTICE](NOTICE).
