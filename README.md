# Ember Relay
**Signed thermal telemetry for instruments that cannot join the network.**

A Raspberry Pi runs a workload inside an isolated test rig. You need its temperature and CPU trace on a second machine, but the Pi has no network route to the collector. Ember batches the readings into one QR code. A phone carries the bytes to the receiver, which authenticates the instrument and stores each sequence once.

```text
Pi  /proc/stat + thermal_zone0     phone                   receiver
    sample → sign → SQLite ──QR──▶ scan → deliver ──HTTP──▶ verify → commit
    replay sequence 1 ───────────────────────────────────▶ duplicate + first timestamp
```

The instrument needs a display or terminal. The phone needs connectivity to the receiver at delivery. A remote SSH terminal still uses a network link to display the QR. For a physical isolation test use a screen attached to the Pi.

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

## Implementation and checks

- [Packet format](relay/packet.py), [durable storage](relay/storage.py), [receiver](relay/receiver.py), [phone UI](relay/courier.html)
- [AWS deployment](infra/telemetry.md) uses API Gateway, Lambda and conditional DynamoDB writes.
- [Optional acquisition control](apps/web/README.md) uses separate signed permits and receipts for supervised jobs. It is independent of E1 delivery.
- Run `python -m tools.check` for repository checks. With Node 22, Chrome and `npm ci`, run `node apps/web/test-optical.mjs` after building the archive. It decodes rendered terminal modules and checks browser retry and replay.
- [Credits](ATTRIBUTION.md) · [Operator trial](research/operator-scoring.md)
