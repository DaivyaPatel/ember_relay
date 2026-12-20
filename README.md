# Ember Relay

**Signed telemetry over QR for disconnected Raspberry Pi instruments**

A technician visits a winter air-quality station after its uplink goes down. Before leaving the site, they want a record of how hard the logger is working. Ember Relay samples the Pi's processor temperature and CPU utilization, stores a signed batch locally and puts the entire batch into one QR code. A phone can deliver it when it reaches the collector's network.

The current sensors measure **logger health**. Air quality and outdoor temperature are outside the scope of the prototype.

[Project writeup](WRITEUP.md) · [Run the lab](#run-the-terminal-lab) · [Hardware setup](#capture-a-physical-trace) · [Packet layout](#e1-on-the-wire) · [AWS receiver](#aws-receiver) · [Demo guide](research/walkthrough.md)

## Measured on a Raspberry Pi 4

| Evidence | Observation |
| --- | --- |
| Source | Model B Rev 1.5, 64-bit Linux |
| Trace | 8 samples over 4.010 seconds, 40.89–41.87 °C, 0–1% CPU |
| Packet | Sequence 1, reference `1976050afcac`, 67 bytes before signing |
| First delivery | 22:41:38, signature verified and committed |
| Second delivery | 22:42:06, same reference, marked duplicate |
| Persistent result | One SQLite inbox row with the original receipt time |

This run used an SSH terminal to display the QR and a phone to reach a laptop on the LAN. It demonstrates optical transfer and duplicate handling. The winter station is a proposed use case. A field trial with a physically isolated logger remains open.

## Delivery protocol

```mermaid
sequenceDiagram
    participant P as Raspberry Pi
    participant F as Phone
    participant R as Receiver
    participant D as SQLite or DynamoDB
    P->>P: Sample, sign and commit to outbox
    P-->>F: QR with signed envelope in URL fragment
    F->>R: GET / (without fragment)
    R-->>F: Self-contained delivery page
    F->>R: POST /frames with envelope
    R->>R: Verify pinned key and parse E1
    R->>D: Insert by node and sequence
    D-->>R: First receipt time
    R-->>F: 201 stored
    F->>R: Retry identical packet
    R->>D: Compare with committed body
    R-->>F: 200 duplicate, original receipt time
```

The phone needs a route to load the page and to deliver. If it loses connectivity after loading, leave the tab open and retry. If the page never loads, keep the QR for a later scan. A local Pi display removes the SSH dependency.

## Run the terminal lab

Use Python 3.13 from the repository root in an activated virtual environment.

```sh
python -m pip install --require-hashes -r requirements/core.lock
python -m pip download --no-deps --require-hashes -r requirements/optical.lock -d .runtime/optical
python -m tools.optical_build
python dist/ember.pyz demo
```

The lab generates a temporary key, signs eight synthetic readings, reopens its outbox and verifies three responses. Expect **201 stored**, **200 duplicate**, **400 rejected**. The third transmission changes one character inside the encoded payload. No AWS account, staff session or Pi is needed.

On Windows with a prepared `.venv`, use `.\ember.cmd demo`. To test the phone, replace the example address with your laptop's private Wi-Fi IPv4 address.

```powershell
.\ember.cmd bench --bind 192.168.1.42
```

Maximize the terminal. Scan the QR with a phone on the same trusted LAN, open the link, tap **Deliver frame**, then **Resend same frame**. Compare the reference and receipt time. Ctrl+C stops the bench and removes its temporary database. [Recording guide](research/walkthrough.md)

## Capture a physical trace

Copy `dist/ember.pyz` to a Linux Pi with Python 3.13 and cryptography installed. On a fresh instrument run `python3 ember.pyz init` once. Transfer only the public `~/ember-node/desk.der` to the laptop through a trusted channel. Keep the private key and sequence database together on the instrument.

```sh
# Laptop, from this repository
python dist/ember.pyz listen desk.der --bind 192.168.1.42

# Pi, in a separate terminal
python3 ember.pyz capture http://192.168.1.42:8787 --count 8
python3 ember.pyz replay http://192.168.1.42:8787 1

# Laptop, after delivery
python dist/ember.pyz history
```

Use `--home PATH` before the command for an existing instrument directory. History reports holes up to the highest received sequence. Deliver a missing frame later and the gap closes. The sender receives no automatic acknowledgement and retains the original signed frame.

### Unattended capture on Linux

Interactive capture prompts for the instrument passphrase. For a scheduled run, supply a single-line credential file through a service manager. Use a regular file owned by the service user with mode 0400 or 0600. Keep it outside the repository and separate from the encrypted signing key. The flag takes a path. Never put the passphrase itself on the command line.

```sh
python3 ember.pyz capture http://192.168.1.42:8787 --passphrase-file /run/credentials/ember.service/instrument
```

This records one batch and prints its QR to standard output. A scheduled run still needs a display or later replay for optical delivery. Anyone able to read both the credential and key can sign as the instrument. File mode checks require POSIX. On Windows use the interactive prompt.

## E1 on the wire

| Big-endian field | Bytes | Meaning |
| --- | ---: | --- |
| E1 | 2 | Format marker |
| Node | 8 | SHA-256 prefix of the enrolled public DER |
| Sequence | 8 | Monotonically allocated per instrument |
| Start | 8 | Instrument Unix time in milliseconds |
| Count | 1 | 1–32 samples |
| Each reading | 5 | Elapsed ms (u16), centi-degrees C (i16), busy CPU percent (u8) |

Eight readings take 67 bytes before signing. ECDSA P-256 with SHA-256 authenticates the body against the pinned public key. The QR carries the encoded envelope in a URL fragment. The browser posts it to `/frames` on delivery. The receiver compares the full body for an existing node and sequence. A different signed body at that sequence returns 409. A storage error returns 503 so the same frame can be retried.

The QR is readable by anyone who sees it. Use non-sensitive data, trusted LANs for the development HTTP receiver and HTTPS for remote delivery. The signature cannot establish clock accuracy, sensor calibration or whether an unseen batch was lost. Keep the original QR or outbox until delivery is confirmed.

## Receiver invariants

The storage key is `(node, sequence)`. The short reference helps operators compare receipts. The receiver checks the complete signed body when deciding whether two deliveries match.

| HTTP | Result | Operator action |
| --- | --- | --- |
| 201 | First durable insert | Keep the receipt |
| 200 | Same body already stored | Stop retrying |
| 400 / 413 | Invalid frame or oversized request | Recheck the QR and enrolled key |
| 409 | Different valid body for an occupied sequence | Investigate a counter reset or a copied instrument state |
| 503 | Storage outcome unavailable | Retry the original frame |

A SQLite immediate transaction serializes sequence allocation at capture. The collector serializes local inserts independently. DynamoDB uses a conditional write followed by a consistent read on collision. An out-of-order frame can fill a gap without changing later frames. This gives one stored body per key across retries. Delivery itself can still fail.

## AWS receiver

[The SAM template](infra/telemetry.yaml) defines an HTTP API, a Python 3.13 Lambda, a DynamoDB table and a seven-day log group. The same [receiver module](relay/receiver.py) serves both the laptop and Lambda. The AWS adapter maps the binary node identifier and sequence to `NODE#…` and `E1#…` keys. The Lambda environment pins a single public key.

**Verified locally** with AWS SAM CLI and a Moto-backed handler test. The test sends a signed request twice, checks the original receipt time, rejects a conflicting write and verifies that one item remains. Live E1 deployment is unverified.

```sh
# Prepare dist/receiver.zip using infra/telemetry.md first
sam validate --lint -t infra/telemetry.yaml --region ap-south-1
# Requires boto3 and moto[dynamodb] in the test environment
python -m pytest -q tests/test_telemetry.py::test_receiver_aws
```

[Deployment and teardown](infra/telemetry.md) · [Storage implementation](relay/storage.py) · [Telemetry tests](tests/test_telemetry.py)

## Reproducible optical checks

The [test record](research/optical-results.md) separates one physical delivery from 24 software decodes. The [browser harness](tests/test-optical.mjs) renders QR modules, decodes them using ZXing and exercises an offline retry against a temporary receiver. The receiver pins **one instrument public key per instance**. Serving a fleet would require a trusted enrollment registry and a key rotation policy.

## Implementation and checks

- [Packet format](relay/packet.py), [durable storage](relay/storage.py), [receiver](relay/receiver.py), [phone UI](relay/courier.html)
- [AWS deployment](infra/telemetry.md) uses API Gateway, Lambda and conditional DynamoDB writes.
- Run `python -m tools.check` for repository checks. With Node 22, Chrome and `npm ci`, run `npm test` after building the archive. It decodes rendered terminal modules and checks browser retry and replay.
- [Credits](ATTRIBUTION.md) · [Operator trial](research/operator-scoring.md)
