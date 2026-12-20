# Failure and concurrency evidence

19 December 2026, local Windows test environment, Python 3.13, SQLite,
headless Chrome, Node 22 and Moto in ap-south-1 mode. All shifts and keys
were synthetic. No staff or passenger data was used.

## One place and two competing writers

Each actor reads once and writes only if its own earlier read saw a free
place. Legal schedules preserve each actor's read before its write.

| Schedule | Promises for one place |
| --- | --- |
| read-A write-A read-B write-B | 1 |
| read-A read-B write-A write-B | 2 |
| read-A read-B write-B write-A | 2 |
| read-B read-A write-A write-B | 2 |
| read-B read-A write-B write-A | 2 |
| read-B write-B read-A write-A | 1 |

Four of six schedules produce two promises. This enumerates orderings.
Their frequencies on a running system are unknown.

## Ten fresh shifts with guarded writes

Run `python -m pytest -q -s tests/test_dispatch.py -k atomic_evidence`
with [the emulator dependencies](../apps/cloud/README.md). Check that ten
cases pass. Skips mean the experiment did not run. Worker IDs start at 0.

| Runs | 32 competing claims per run | 16 desk confirmations per run | 8 return uploads per run |
| --- | --- | --- | --- |
| 1 through 10, identical counts | Worker 31 issued, workers 0 through 30 conflicted, zero unavailable | 1 recorded, 15 existing, 1 distinct receipt | 8 matching acknowledgements with 1 timestamp |

Each shift began with a fresh key pair, manifest, table and desk file.
An independent scan found one winning mapping and one R1 reservation in
each. Every final desk ledger held one R1 visit and its original receipt.
The cloud row was ARRIVED. Local pending stayed at one until the separate
desk reconciliation step, which this contention test deliberately omits.

There were 320 claim attempts, 160 confirmations and 80 uploads. A barrier
released each group. Individual emulator calls are serialized for Moto
safety. The repeated last-index winner suggests local scheduling bias.
These results cannot establish fairness, AWS concurrency or capacity.

## Failure register

Run the optional environment with `python -m pytest -q tests/test_dispatch.py tests/test_rescue.py tests/test_admission.py tests/test_outbox.py tests/test_access.py tests/test_ledger.py`.
Run `npm run build:shift` and `npm run test:shift` for the browser checks.
Backend tests exercise actual verification and ledger operations. Chrome
uses intercepted HTTP to test rendering and actions independently.

| Challenge | Expected | Observed locally |
| --- | --- | --- |
| Altered signature, signed wrong site, prior shift | Review without admission | Preview and direct confirmation returned review with zero visits and zero receipts. The review screen directs assistance and offers no confirmation. |
| Wrong origin, missing grant, expired session or no explicit confirmation | No write | Permission checks denied the attempts. Ledger remained available for the authorized action. |
| Eight competing local jobs | One W1 visit only | One recorded and seven occupied. No R1 entry or receipt. Browser showed already recorded. |
| Process exit after commit before display | Recover original evidence | Windows child exited. Reopened desk returned existing and identical receipt. Browser reload offered original receipt with delivery pending. |
| Dropped claim response | Reuse scoped request | Browser reload reused the same UUID. Emulated retries returned the stored ticket. |
| Dropped relay response | Display uncertainty until matching acknowledgement | Browser showed delivery unknown then cloud confirmed on retry. Replayed valid evidence kept its original acknowledgement. |
| Desk offline during phone success | Desk remains pending until matching response | Manual desk retry recovered the same timestamp and cleared pending. A timed-out and a mismatched reply had left it pending. |
| Background delivery blocked during local processing | No SQLite lock across upload | W1 committed during the pause. Phone and manual delivery converged on one acknowledgement before delayed delivery returned. |
| Valid local job followed by remote job | One job per slot | Independent local query found one W1 and one R1, with only one pending A1. |

No unauthorized visit or arrival was observed in these cases.

## Generated QR images

Run `node apps/web/decode-trial.mjs` and then
`python -m tools.optics generated .runtime/generated-scans.json`.
The [recorded measurements](generated-scans.json) contain no QR values.
P1 is the pass toward the desk and A1 is the receipt toward the phone.
Each direction used ten image scales from 4 to 13 pixels per module at
each contrast. The two reference codes were reused. High contrast used
black on white and reduced contrast used #484848 on #a8a8a8. Timing starts
after PNG generation with a warmed WASM reader. A missed read allows one
retry. A result at or above five seconds counts as a timeout. Successful
durations include retries, with p95 at rank ceil(0.95 * n).

| Direction | Condition | First / total | Extra attempts | Failures | Timeouts | Successful n | Median ms | p95 ms |
|---|---|---|---|---|---|---|---|---|
| P1 | high | 10/10 | 0 | 0 | 0 | 10 | 8.68 | 15.57 |
| P1 | reduced | 10/10 | 0 | 0 | 0 | 10 | 8.65 | 15.78 |
| P1 | all | 20/20 | 0 | 0 | 0 | 20 | 8.65 | 15.57 |
| A1 | high | 10/10 | 0 | 0 | 0 | 10 | 8.66 | 18.98 |
| A1 | reduced | 10/10 | 0 | 0 | 0 | 10 | 9.63 | 19.77 |
| A1 | all | 20/20 | 0 | 0 | 0 | 20 | 9.29 | 18.98 |

## Evidence still missing

- Physical phone to Pi desk and desk to phone, camera permissions on actual
  devices, screen glare, brightness, framing and acquisition time. Generated
  contrast is not illumination. Use 10 bright and 10 dim attempts per
  direction. Record source physical, direction P1 or A1, condition bright or
  dim, index 1 through 10, attempts including retries, outcome success, failed or
  timeout, and elapsed ms. Run `python -m tools.optics physical FILE` on
  the separate JSON array. Include all failures and timeouts.
- Pi cold boot, isolated LAN, SSH tunnel, real loss of power and storage
  durability. A Windows process exit tests only the process boundary.
- AWS staff deployment, production IAM and KMS, live DynamoDB races,
  throttling, Lambda failure logs, deployed retry paths and cleanup audit.
- Actual separate mobile and desk links, operator timing, unaided recovery
  and review of draft Hindi. See [the local outage report](outage-results.md).
