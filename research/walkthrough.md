# Can a receipt get ahead of a disconnected desk?

A fictional rescue team reaches a winter shelter while the desk has lost
its internet connection. A second team needs a decision. Dispatch can see
a promise it made, but cannot assume that the first team arrived.

Ember Relay separates a reserved position (R1) from a desk walk-in (W1).
The caretaker verifies the signed pass offline and decides whether to record
the visit. SQLite saves the visit and its signed receipt together. A connected
phone can carry the receipt back to dispatch. Replaying the pass retrieves
the existing result. A receipt records a handoff, never a vacancy.

## Reproduce locally

Follow the root [setup instructions](../README.md) through the Python core lock
and pip check. Stay in the activated environment at the repository
root. Install Chrome for the final command. No AWS login or camera is needed.

```sh
npm ci
python -m tools.doctor
python -m tools.check
python -m pytest -q tests/test_rescue.py::test_preview_and_dispute tests/test_outbox.py::test_restart_and_retry
npm run build:shift
npm run test:shift
```

The first targeted test generates temporary signing keys, approves a new
manifest and provisions a fresh SQLite desk. It checks a walk-in, one
confirmed rescue visit, replay and a conflicting ticket. Expect two visits
and one queued receipt. The second test exercises restart and retries until
the original receipt is acknowledged and reconciled. Both use temporary
files. The separate browser test decodes QR images and exercises the staff
screens with intercepted HTTP. It does not contact the Python desk.

For the timed end-to-end experiment with optional service dependencies,
follow [the outage experiment](outage-results.md). Across five matched
synthetic pairs, control saw a receipt before reconnect in five phone runs
and zero desk-only runs. The simulated 120-second cut determines most of
the timing advantage. Neither field performance nor a real shelter outcome
has been measured. See also the [allocation race](failure-evidence.md).

## Rehearsal on 19 December 2026

A tracked-file export of 40ab002 on Windows used a new virtual environment
and a clean npm install. Python, SQLite, Node and npm were ready. The
offline checks passed with 236 Python tests passing and 30 skipped, plus
web, vector and wheel checks. The Chrome handoff passed after building
both bundles. The core install lacked ZBar and optional service packages.
Physical camera, Pi and cloud probes were outside this rehearsal.

## What ran where

The AWS deployment used CloudFormation in Mumbai and an IAM-protected
API Gateway health route backed by Lambda. Unsigned requests returned 403
and the signed health request returned 200. The stack provisioned DynamoDB
and a KMS key. The handoff tests used emulation and local test keys.
The health result does not establish a deployed reservation service.

ChatGPT and Codex assisted with planning, code, testing, debugging, Hindi
drafts and documentation. See [credits and source limitations](../ATTRIBUTION.md).

## Recording plan · 2 min 45 sec

| Time | What to show and say |
| --- | --- |
| 0:00–0:17 | Introduce the fictional teams and the two separate commitments. Label laptop windows as simulated devices. |
| 0:17–0:43 | Show a redacted AWS health result separately from the local two-team race. Follow the winning short reference. |
| 0:43–1:00 | Show the simulated desk link going down and a W1 walk-in. R1 still belongs to the winning team. |
| 1:00–1:22 | Preview the pass. Pause for caretaker confirmation. Show the recorded visit and pending receipt. |
| 1:22–1:40 | Repeat the same pass. Check that the visit count has not changed. |
| 1:40–2:02 | Keep the desk and control visible in one continuous take. Return the receipt by phone. Show the matching reference and control confirmation while the desk remains disconnected. |
| 2:02–2:25 | Compare the five paired runs. Explain why the scheduled wait matters. |
| 2:25–2:45 | State what was emulated. End with the caretaker's authority and the need for human review when evidence is missing. |

This is a shot list. Only use observed results. Mask session data, account
details, codes and full tickets throughout. Reject a take if the reference
changes or the desk reconnects before the claimed return.
