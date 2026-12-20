# Dispatch service tests

The SAM deployment currently exposes only the IAM health probe. The optional staff
update below requires separate approval, artifact staging and enrollment.

In an isolated Python 3.13 test environment with the repository's core
dependencies installed, add `boto3==1.45.5` and `moto[dynamodb]==5.2.7`.
Run `python -m pytest -q tests/test_access.py tests/test_dispatch.py`.
These optional integration tests use disposable emulated tables and a
synthetic signing fixture. They never require AWS login. The threaded test
serializes individual emulator calls to keep in-process storage consistent.
It measures neither real AWS concurrency nor latency.

A trusted operator must authenticate staff and the enrolled desk before
calling Sessions.issue. Never expose that method as an anonymous route.
Grant dispatch and relay actors the same team alias only after confirming
membership. A desk grant is consumed by one successful acknowledgement
within 60 seconds. Staff grants expire after 15 minutes. Expired grants
remain inert until cleaned up. Keep the session table contents private.

The payload v2 adapter expects the configured HTTPS origin and a bearer
session. POST /ready takes the approved digest. POST /claims takes a
canonical UUIDv4 requestId, site, shift and slot. Persist that request ID
through timeouts. Retry unchanged even if the desk goes offline. A conflict
requires human review. GET /claims/{ticket} accepts the ticket or short
reference for scoped status. GET /passes/{ticket} returns a stored issued
pass only to authorized team members. POST /close requires control and the
matching digest. Closing does not release a reserved place.

Use the short reference and status timestamps for demonstration. Keep
tickets, passes, receipt tokens, staff credentials and raw request bodies
out of screenshots and logs. A synthetic test does not establish KMS use.

## Relay and reconciliation

POST /session validates the requested role against the authenticated grant.
POST /team-pass returns an issued team pass. POST /timeline returns a
control-only summary for this single-slot prototype. None of these requests
issues credentials. The operator must enroll the actor separately.

POST /receipts accepts an A1 from an authorized team relay or the enrolled
desk's separate delivery grant. Desk readiness is not required for returns.
The first successful update fixes the arrival timestamp. Replays of valid
evidence for that ticket return the stored result. The desk saves this
acknowledgement before sending its ticket, digest and arrival timestamp to
POST /reconcile. A control close checks both the active manifest and the
allocation in one transaction. An outstanding pass or unacknowledged desk
blocks closure. Do not replace a shift file to bypass this check.

The emulator tests cover conditional writes, missed responses, parallel
transport paths and shift closure. Deployment still needs a reviewed runtime
role, session enrollment, authenticated routes, and real AWS verification.

## Optional Mumbai staff update

Prepare the core environment and the [browser build](../web/README.md).
Build the unchanged smoke function from infra/template.json with SAM.
Add apps/cloud/src and packages/protocol/src to PYTHONPATH. In an empty
wheel directory download only the cryptography, cffi and pycparser versions
from requirements/core.lock for CPython 3.13 x86_64 Linux. Use pip download
with --only-binary=:all: --no-deps --python-version 3.13 --implementation cp
--platform manylinux_2_28_x86_64 --platform manylinux2014_x86_64.
Run `python -m tools.backend WHEEL_DIRECTORY` at the repository root.
The build checks the wheel hashes against the lock, bundles the staff
assets and writes dist/backend.zip and dist/backend.json.

Stage the ZIP privately in the stack region at the printed content-addressed
key. Review ownership, checksum and deployment-role read access to that
object. Use ArtifactBucket for the bucket name in a change set for the
existing stack. Keep the health API, table and signing key intact.
Review the additional functions, invocation permissions, log groups,
API and role changes before execution. No build command deploys the stack.
Remove dedicated artifacts after teardown.

The separate StaffOrigin serves public static assets and eight POST routes
on the default stage. The application checks the gateway origin and bearer
session. This exposes a metered HTTPS endpoint even to callers who fail
authorization. The browser sends the same origin automatically. A desk
must use that exact origin and the corresponding delivery host. Only
Signer handles claims with KMS. Receipt handles readiness, arrivals,
reconciliation and closure. Reader handles session checks, passes and
timelines. The static handler has no table or signing grant. All new
log groups use seven-day retention.

Registration is a trusted operator operation. Register a fresh shift once
with separately approved manifest digests, verified KMS and desk public
keys and the enrolled desk ID. Shift.register stores public verification
material with the active record. A pre-existing active row blocks registration.
Do not overwrite it or issue grants through a public route. An unregistered
service cannot process handoffs. Before use, verify denied requests,
one-use readiness, a signed claim, duplicate delivery and reconciliation
against the deployed table. Run the local handler test with
`python -m pytest -q tests/test_backend.py tests/test_dispatch.py`
in the emulation environment. This cannot prove deployed permissions.
