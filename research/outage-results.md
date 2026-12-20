# When did control see the receipt?

Local simulation on 19 December 2026, Windows, Chrome headless, Python 3.13,
Node 22, Moto in ap-south-1 mode and independent SQLite ledgers. The staff
bundle came from b01d050. All times below are seconds. There were no
physical devices, carriers, operators or AWS endpoints in the experiment.

The simulation checked whether the relay could bypass a scheduled wait.
The desk committed at about 30 seconds and regained its simulated link at
120 seconds. That design leaves about 90 seconds for relay to get ahead.
Do not use the observed difference to predict field latency, operator response times
or instrument throughput.

| Pair | Synthetic desk-only delay | Synthetic phone relay delay | Seconds saved |
|---|---|---|---|
| 1 | 91.181 | 0.568 | 90.613 |
| 2 | 90.226 | 1.144 | 89.082 |
| 3 | 91.197 | 0.335 | 90.863 |
| 4 | 90.261 | 1.188 | 89.072 |
| 5 | 91.247 | 0.361 | 90.886 |

Synthetic desk-only confirmed before reconnection in 0/5 runs.

Synthetic phone relay confirmed before reconnection in 5/5 runs.

Median reduction in this simulation was 90.613 seconds across 5/5 usable pairs.

| Run | Pair | Path | Cut | S | F | R | Desk ack | Attempts at seconds | Outcome |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 1 | Synthetic desk-only | 0.002 | 30.031 | 121.211 | 120.015 | 120.085 | desk 120.015 | reconciled |
| 2 | 1 | Synthetic phone relay | 3.010 | 30.011 | 30.579 | 119.999 | 120.059 | phone 30.302, desk 119.999 | reconciled |
| 3 | 2 | Synthetic phone relay | 5.999 | 30.042 | 31.185 | 120.008 | 120.064 | phone 30.114, desk 120.008 | reconciled |
| 4 | 2 | Synthetic desk-only | 9.002 | 30.035 | 120.261 | 119.999 | 120.068 | desk 119.999 | reconciled |
| 5 | 3 | Synthetic desk-only | 12.011 | 30.007 | 121.205 | 119.993 | 120.070 | desk 119.993 | reconciled |
| 6 | 3 | Synthetic phone relay | 15.000 | 30.035 | 30.369 | 120.007 | 120.073 | phone 30.116, desk 120.007 | reconciled |
| 7 | 4 | Synthetic phone relay | 18.013 | 30.024 | 31.212 | 120.001 | 120.062 | phone 30.091, desk 120.001 | reconciled |
| 8 | 4 | Synthetic desk-only | 21.006 | 30.023 | 120.283 | 120.000 | 120.083 | desk 120.000 | reconciled |
| 9 | 5 | Synthetic desk-only | 24.006 | 30.023 | 121.270 | 120.005 | 120.071 | desk 120.005 | reconciled |
| 10 | 5 | Synthetic phone relay | 27.011 | 30.015 | 30.377 | 119.996 | 120.040 | phone 30.091, desk 119.996 | reconciled |
| 11 | separate | Both links down | 30.042 | 29.978 | 121.178 | 119.974 | 120.031 | desk 119.974 | reconciled |

## Reading the table

Cut is the start offset on the common stopwatch. All other times in that
row are relative to its cut. S is the observer receiving the committed desk
result. F is the first matching visible ARRIVED heading sampled after a
verified database read. R is the actual restore action. Desk ack records
the response separately. Each scheduled R was 120 seconds. A tie at R
does not count as early. All eleven runs ended with one remote job,
zero local jobs, one cloud arrival, no pending receipt and a reconciled desk.
Both links down was a recovery check outside the five pairs.

The phone path was available for both members of each pair, used only for
Synthetic phone relay. The recovery check disabled it. Each phone attempt
included generating and decoding the original A1 as an in-memory QR image
before submission. Each desk attempt was an explicit retry of the pending
receipt. No extra operator retries or interventions occurred. A repeat
upload had to return the same acknowledgement.

## Reproduce and interpret

Install the emulation dependencies in [the cloud test guide](../apps/cloud/README.md)
and run the [staff build](../apps/web/README.md). Put the repository root,
apps/cloud/src, apps/desk/src and packages/protocol/src on PYTHONPATH.
Set TRIAL_PYTHON to the test interpreter. Run `node apps/web/outage.mjs`
from the checkout with Chrome installed. The optional `--check` is an
accelerated wiring check only. Run `python -m tools.evidence FILE` on the
timestamped JSON under .runtime. Only publish the summarized fields.

A requested 250 ms delay measured 264.8 ms on the Node monotonic clock.
The same observer timed commit response and the Chrome DOM check. Times
were never subtracted across devices. The script starts shifts three seconds
apart, with alternating order and separate fresh keys and storage. They
overlap on one machine and share one control display. It samples the
emulated backend every two seconds and refreshes the page with that snapshot.
API transport is intercepted. S does not include desk rendering time and
the QR timing omits camera acquisition and human reaction. The link cut is
a transport gate, not a physical disconnection. Timing cues more than one
second off schedule are deviations. Missing observations stay unknown and
invalid pairs are excluded from the median. End observations at 180 seconds.
A field replication still needs separate links and the continuous recording.
