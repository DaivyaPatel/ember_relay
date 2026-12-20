# Recording a transmission in 90 seconds

**0–12 s** Show the Pi and the receiving laptop. Explain the constraint. “This test rig can show a reading but cannot connect to our collector. The phone is the transport.”

**12–32 s** Run capture with eight samples. Show the sequence, reference and QR. Point out that elapsed time, temperature and utilization occupy five bytes per sample. Use a local display to demonstrate network isolation. Label an SSH display or synthetic bench explicitly.

**32–53 s** Scan on the phone, check the destination, open the page and tap Deliver frame. Match the reference on the laptop and show the thermal trace. If demonstrating retry, disconnect the phone only after loading the page, attempt delivery, reconnect and retry in the same tab.

**53–70 s** Tap Resend same frame. Show the duplicate response and unchanged first receipt time. For a persistent receiver, run history in a second terminal.

**70–90 s** Run the synthetic CLI demo. Point out the rejected altered packet. “The receiver can accept a late packet and still tell a retry from a second measurement.”

Keep passwords, keys, account pages and operator codes off camera. Record the lab separately if no physical trace is available.
