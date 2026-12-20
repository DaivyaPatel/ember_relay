# Optical transport trial

Use a fresh bench per trial. Record device class, screen width, lighting, distance, first scan time and delivery latency. Mark synthetic runs separately from hardware runs.

| Task | Observable pass condition |
| --- | --- |
| Scan | Phone opens the intended receiver without editing the link |
| Disconnect after page load | Operator recognizes that delivery remains unknown |
| Reconnect and retry | Receiver stores the intended frame |
| Repeat | One sequence, identical reference and first receipt time |
| Late data on a persistent receiver | History gap disappears after the missing frame arrives |

Count attempts and failures, including unreadable symbols. Report the denominator with each rate. Do not infer successful delivery from a scan alone.
