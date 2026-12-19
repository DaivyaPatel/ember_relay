# Offline caretaker desk

See [Changing operators and recovering a lost desk](HANDOVER.md).

Install on the Pi with Python 3.13 in a private environment before disconnecting.
From the checkout run `npm ci --ignore-scripts` then `npm run build:shift`
before `python -m pip install ./packages/protocol './apps/desk[server]'`.
The build embeds the camera decoder in the installed desk package. A
source-only install without the build falls back to the text-only form.
Keep the shift folder outside the repository, owned by the operator, mode 0700.
Use one authoritative machine and file for a shift. Never initialize a replacement
file to recover a missing ledger.

1. For first enrollment only, run
   `python -m ember_desk.provision init SHIFT/keys SHIFT/desk.der`.
   Keep the encrypted key on the desk. Exchange only public DER keys.
2. Place the approved manifest in `SHIFT/manifest.json` and the dispatch public
   key in `SHIFT/cloud.der`. Obtain both independently confirmed fingerprints
   and shift digests. Do not approve values from the folder alone.
3. Run `python -m ember_desk.server init SHIFT` once. For routine startup run
   `python -m ember_desk.server serve SHIFT` from a private terminal.
   The session expires after 15 minutes. Stop and restart serve for a new one.
   Do not record or share the terminal.
4. Compare the Pi SSH host key fingerprint with the one displayed on the Pi
   console before trusting it. Stop on mismatch. From the laptop with the
   verified host already in known_hosts, run
   `ssh -N -o StrictHostKeyChecking=yes -o ExitOnForwardFailure=yes -L 127.0.0.1:8765:127.0.0.1:8765 operator@PI_HOST`.
   Open http://localhost:8765 and enter the temporary session from the terminal.
5. Check W1 before confirming a walk-in. Scan or paste a signed pass for a
   read-only R1 preview. Cancel with Escape. Confirm only after in-person review.
   For an uncertain response, recheck the same ledger and original pass.
   A repeated ticket recovers its original receipt. A dispute needs human
   review. Never treat an error as a reason to turn someone away.

For the hardware check, disconnect WAN only, cold-start the Pi and reconnect
the tunnel. Check the browser network panel for localhost-only requests.
Confirm a separate LAN device cannot open port 8765 at the Pi's LAN address.
Record results separately from simulated HTTP and process-restart tests.
Use a single frame or a still image. Hide the receipt when the phone has
finished reading it. Pending means the desk still needs an acknowledgement.

To exercise the HTTP test, install the server extra and httpx 0.29.0 in the
test environment, then run `python -m pytest tests/test_rescue.py`.

## Delivery after an outage

The default launch works entirely offline. To enable delivery to a trusted
service with routes at its HTTPS root, add
`--delivery-host HOST --staff-origin https://STAFF_HOST` to the serve command.
Enter the enrolled desk's short-lived delivery grant privately at the prompt.
Never supply the grant in the command line. Restart serve with a fresh grant
after expiry. Existing receipts and retry times stay in the same shift file.

The desk retries transport, rate-limit and service errors with jitter up to
ten minutes. Authentication and evidence errors require review and manual
retry. A successful phone upload leaves the local receipt pending until the
desk obtains a matching acknowledgement. A subsequent reconciliation tells
control the desk stored it. Keep this service running until synchronized.
