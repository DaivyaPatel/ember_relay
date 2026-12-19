# Ember Relay

Ember Relay is a winter shelter handoff prototype. [Reproduce the offline handoff](research/walkthrough.md) or review the [shift handover and recovery guide](apps/desk/HANDOVER.md). The deployed health check covers liveness only.

| Directory | Public interface or responsibility |
| --- | --- |
| apps/cloud | Lambda entry point `ember_cloud.handlers.health` |
| apps/desk | Local callable `ember_desk.handlers.health` |
| packages/protocol | Shared `PROTOCOL_VERSION`, `Position`, `Manifest` and `ApprovedShift` from `ember_protocol` |
| apps/web | Browser client |
| research | [Shelter interview and offline handoff exercise](research/handoff-interview.md) |
| infra | [SAM stack and authenticated health check](infra/README.md) |
| tools | Development commands |
| tests | Package boundaries and isolated wheel checks |

Each application depends on the protocol package. Applications cannot import one another. Camera and desk server dependencies belong only in the desk environment.

## Shift contract

Use `Manifest.new` once per synthetic DEMO7 shift. Supply distinct physical
position IDs for R1 (cloud) and W1 (desk), plus lowercase SHA-256 fingerprints
of the two public keys in DER SubjectPublicKeyInfo format. Physical IDs use
1 to 32 uppercase ASCII letters, digits, underscores or hyphens, starting
with a letter or digit. Share `canonical_bytes()` with the other party and
load it with `Manifest.from_json` to preserve the same shift ID.

`ApprovedShift` requires both independently supplied digests to match the
immutable manifest. This checks agreement only. Authentication, shift
activation and preventing reuse of an old shift require separate controls.

## Signed QR transport

Use `ember_protocol.encode_envelope(body, signature)` with the exact signed
bytes. The QR text contains two unpadded base64url fields separated by one
period and is limited to 512 ASCII characters.

`verify_envelope(token, verify)` requires a trusted verifier selected by the
receiving endpoint. The callback receives the original body and signature as
bytes and must return `True` for a valid signature. Invalid framing or a
negative result raises `EnvelopeError`. Verifier exceptions propagate.
Use the typed entry points for handoffs. Both require the current approved
shift and a verifier bound to the expected authority's trusted public key.

- The desk calls `verify_pass(token, active=shift, verify_cloud=check_cloud)`.
- Dispatch calls `verify_receipt(token, active=shift, verify_desk=check_desk,
  expected_ticket=ticket)` using the ticket from the stored allocation.

Both require a compact five-string JSON array for the active site, shift
and R1. Handle `MessageError.reason` for manual review. Never log the raw
QR text. Successful validation does not write a visit or confirm an arrival.

After verification, compare `message.handoff_id` across scans. It contains
the site, shift, slot and ticket. A copied pass and a newly signed copy of
the same reservation share this identity. A matching receipt refers to
the same handoff but cannot act as a pass. The code does not identify the
passenger or authorize another admission. A desk must still check its
durable visit ledger and obtain caretaker confirmation.

## Signing and verification

Install the updated core lock before using the signing modules. Use the
same approved shift throughout a handoff. Public keys are DER
SubjectPublicKeyInfo bytes. The adapters check the fingerprints in the
manifest and require P-256 keys.

- `ember_cloud.signing.PassSigner(shift, kms_client, key_id, cloud_spki)`
  sends the original pass body to KMS and verifies the returned signature
  locally before issuing a QR envelope.
- `ember_desk.signing.ReceiptSigner(shift, desk_key)` accepts an existing
  private key and signs receipt bodies offline.
- Call `.sign(ticket)` with a 24-character lowercase hexadecimal ticket.
  Build verification callbacks with `ember_protocol.signatures.verifier`
  using `(shift, "P1", cloud_spki)` or `(shift, "A1", desk_spki)`.

The local checks use ephemeral keys and a simulated KMS client. They need
no AWS credentials. Keep private keys out of source control.

## Desk key provisioning

After core setup, install the protocol and desk packages in the activated
environment. Run the following from the repository root on the intended
desk host. The final command creates a persistent key and prompts for a
passphrase twice. Run it only for first enrollment.

```sh
python -m pip install --no-index --no-build-isolation --no-deps packages/protocol apps/desk
python -m ember_desk.provision init .runtime/desk-keys .runtime/desk-public.der
```

Create the parent directory first if needed. Choose durable, access-controlled
storage for a real desk. Keep the encrypted private file and its passphrase
separate. Never send either to dispatch. To recover the public export,
choose a fresh output path and use the existing store.

```sh
python -m ember_desk.provision export .runtime/desk-keys .runtime/desk-copy.der
```

1. Exchange only the public DER files. Obtain the full SHA-256 fingerprints
   from the trusted operators at the two origins over an independent channel.
   Do not take the expected fingerprints from the received files.
2. Before enabling signing, construct `ember_protocol.trust.TrustedKeys`
   with the approved shift, `cloud_spki`, `desk_spki`, `confirmed_cloud`
   and `confirmed_desk`. This checks both operator values against the
   public bytes and the shift manifest. Operators still authenticate each
   other outside the application.
3. On startup use `ember_desk.provision.DeskSession(directory, passphrase, trust)`
   with a Path and passphrase bytes. Use its `sign(ticket)` for receipts.
   A `KeyReview` error requires staff review. Preserve the original ledger
   and restore the approved key before opening a new session. Never initialize
   a replacement to resume an active shift.

## Setup

Use CPython 3.13.3 and, for web development, Node 22.14.0 with npm 10.9.2.
Run from the repository root with the matching interpreters on PATH.
The locks cover Windows x64 and glibc Linux x64 and ARM64.

Windows PowerShell

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

Raspberry Pi OS (64-bit)

```sh
uname -m  # expect aarch64
python3.13 -m venv .venv
. .venv/bin/activate
```

Install the core tools in the activated environment. Use `npm ci` at the
repository root to install the locked web development tools.

```sh
python -m pip install --only-binary=:all: --require-hashes -r requirements/core.lock
python -m pip check
```

For optional QR image work, create a separate environment with
`python -m venv .runtime/camera`. On Raspberry Pi OS install the system
decoder with `sudo apt install libzbar0`. The Windows wheel bundles ZBar.
Use `.runtime/camera/Scripts/python.exe` on Windows or
`.runtime/camera/bin/python` on Linux in place of `python` below.

```sh
python -m pip install --only-binary=:all: --require-hashes -r requirements/camera.lock
python -c "import cv2; from pyzbar.pyzbar import decode"
```

## Synthetic QR images

After installing the core and camera environments above, run these commands
from the core environment. The generator uses the local protocol package
and runs the image worker in the separate camera environment.

```sh
python -m pip install --no-index --no-build-isolation --no-deps packages/protocol
python -m tools.qr
```

Each run creates an ignored `.runtime/qr-*` directory with 100 synthetic
pass and receipt pairs, public DER keys, a shift manifest, `inputs.json`
and `report.json`. The case IDs pair images such as `P1-000.png` and
`A1-000.png`. These are separate test cases for the same slot.
The report compares ZBar output from each saved PNG with its original
bytes. Missing, multiple or altered results fail the run. These counts
measure software decoding only. No camera or AWS access is involved.

## Two-device browser check

Run `npm run build:scan` to create `apps/web/dist/scan.html`. Open the
file locally on the laptop and follow the [phone exchange steps](apps/web/README.md).
With Chrome installed, `npm run test:scan` tests the built page offline using
generated images and denied camera permission.

## Environment diagnostics

Run `python -m tools.doctor` from the core environment. It checks Python,
Node and npm against the pins, commits and reads back a temporary SQLite
record, and checks the separate ZBar installation. Use `--storage PATH`
to test an existing data directory. Only core versions and storage affect
the exit code. Optional checks report their own status.

| Option | What it checks |
| --- | --- |
| `--camera` | Opens and releases camera 0 with OpenCV on this machine. Browser permissions still require a browser check. |
| `--pi HOST` | Tests TCP port 22 on the specified Pi without logging in or verifying host identity. |
| `--aws` | Checks the SAM CLI and calls STS using the active AWS profile or environment. This does not verify deployment permissions. |

## AWS readiness

Run `python -m tools.aws_check` to inspect tool availability offline. It
returns a nonzero status while live checks are unverified. See the
[read-only account check](infra/README.md) for prerequisites and limitations.

## Local checks

With both toolchains installed, run the same checks as the Windows and
Linux CI jobs from the repository root in the core environment.

```sh
python -m tools.check
```

Keep browser TypeScript in `apps/web/src` and Node test files under
`apps/web/tests` with the suffix `.test.mts`. Node runs the tests with
experimental type stripping. The check command runs type checking before
the tests and stops at the first failure. Keep live AWS exercises outside
the offline test suite and invoke them separately.

The check command verifies the public handoff examples in `tests/vectors`
with Node's crypto library. It builds fresh wheels in temporary storage and tests each
application with only the shared contract and Python socket access blocked.
To retain wheels locally, run the following commands with one version per
package in `dist`.

```sh
python -m pip wheel --no-index --no-build-isolation --no-deps -w dist packages/protocol apps/cloud apps/desk
python -I -S tests/check_wheel.py cloud
python -I -S tests/check_wheel.py desk
```
