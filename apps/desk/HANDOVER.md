# Changing operators

Use one approved shift, one dispatch allocation (R1) and one desk walk-in
record (W1). The outgoing and incoming operators should compare notes
before transferring responsibility. Keep names, QR images, tickets, keys
and session data out of the notes.

## Compare evidence

Use the Python helper in an authorized local process. The input is a
trusted allocation row from the current shift, never a scanned claim.
The browser status response alone lacks the full matching fields.
This is a library call, with no new HTTP endpoint or remote desk access.

```python
from ember_desk.handover import DispatchRecord, summarize

record = DispatchRecord(row["digest"], row["ticket"], row["phase"])
control_view = summarize(record)
local_view = summarize(record, desk=desk, action=action,
                       reported_dispute=caretaker_flag)
```

Supply a current caretaker action. Pass None for the record if dispatch
cannot be checked. Omit desk and action if the ledger is unavailable.
On read failure stop, preserve the file and use the control view only.
Compare snapshots taken close together and refresh after reconnect.

| Evidence | Next operator's action |
| --- | --- |
| Reserved or issued | Preserve the commitment even without an arrival. |
| Confirmed with local receipt pending | A phone may have delivered it. Let the desk retry the original receipt. |
| Reconciliation due after acknowledgement | Wait for the second sync before closing the handover. |
| Dispute or inconsistent records | Hold for control and caretaker review. Carry verbal disputes forward explicitly. |
| Unknown (None) | Obtain the missing evidence. Only the desk ledger can establish W1, local R1 recording and its queue. |

These flags can overlap. Never add them up or infer vacancies. Record the
shift, observation time, open issues and named responsibility in approved
private notes. Sign out and issue a separate incoming session.

## Lost desk drill

1. Control stops fresh issuance, closes the affected shift using authorized
   Shift.close and verifies closure. If unreachable, suspend dispatch
   operationally and contact all teams. Treat every issued pass as outstanding.
2. The site lead takes the old desk out of service, isolates its network and
   secures the device and database if recovered. Revoke sessions and retire
   compromised signing keys. Cloud closure cannot disable an offline verifier.
3. Compare dispatch commitments, returned receipts, team reports and
   caretaker notes. Escalate missing W1 or R1 evidence to the site lead.
   Keep human assistance available. Never recreate an empty ledger for the
   same manifest. The prototype cannot detect such a manual reset.
4. Resume only after the lead resolves or explicitly accounts for each
   commitment and the old desk is isolated. Independently approve a new
   manifest with a fresh shift ID and replacement keys, provision once and
   check readiness. There is no automatic failover.

In the synthetic loss test, a recorded pass remained on an isolated original
ledger. An empty replacement failed startup. A fresh shift rejected the prior
pass even with the same test keys and wrote zero visits or receipts.
Run `python -m pytest -q tests/test_rescue.py::test_lost_desk tests/test_outbox.py::test_shift_handover`
from the repository root. This checks software behavior only.

## Pilot decision pending

Keep real use on hold. An authorized partner must document consent and
withdrawal with staff, name the site lead with operating authority, rehearse
an accessible non-phone route, and assign key custody, retention and deletion
to a data owner. Name support and incident contacts and test escalation.
Stop for missing consent, inaccessible assistance, lost evidence, conflicting
commitments, suspected key exposure or unreachable escalation. Record the
decision privately and require separate approval before any real use.
