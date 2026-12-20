# Ember Relay | Signed telemetry for disconnected winter monitoring stations

## The problem

A winter air-quality station stops reporting. A technician reaches the site and finds that the Raspberry Pi running the logger is still on, but the network link is down. How can they bring back a trustworthy record of the logger's condition without connecting it to another network?

Ember Relay uses the instrument's display as a data channel. A phone scans a QR code containing a complete, signed batch of measurements. The technician can then deliver the batch to a collector that the Pi cannot reach directly.

## Why use a QR code?

A photograph of a dashboard leaves someone to transcribe the numbers and identify the device. A QR code carries the exact bytes the Pi signed. If the phone has no signal at the site, the technician can save a photograph of the code and scan it later.

Longer traces produce denser symbols that can be harder to scan on small displays. Ember Relay limits each batch to 32 samples and defaults to eight.

## From sensor readings to a QR code

The Pi samples processor temperature from Linux's thermal interface and calculates CPU utilization from changes in the counters in `/proc/stat`. It reads those counters about half a second apart to estimate how much of each interval the CPU spent busy. Recording actual elapsed time preserves any sampling delays.

The E1 binary format uses a 27-byte header for the format marker, instrument identifier, sequence number, capture start time and sample count. Each reading adds five bytes. Two record elapsed milliseconds, two store temperature in hundredths of a degree Celsius, and one stores CPU utilization as a percentage. For example, the Pi stores 41.38 degrees Celsius as the integer 4138. Fixed field sizes let the receiver locate every value without repeating field names for each sample.

Eight readings occupy 27 + (8 x 5) = 67 bytes before signing. The QR code also carries the signature, encoding overhead and receiver address.

The Pi signs the batch using ECDSA P-256 with SHA-256 and saves it in a local SQLite outbox before displaying the QR code. If a scan fails, the operator can redisplay the original signed batch without taking new measurements or assigning a new sequence number.

## How the receiver trusts the instrument

Before the first transfer, the operator gives the receiver a trusted copy of the Pi's public key. The private key stays on the Pi. The phone can carry the measurements without gaining the ability to sign them.

The QR code places the signed packet after the `#` symbol in a URL. When the browser requests the delivery page, that fragment stays on the phone. The page reads it locally and submits the packet when the technician taps **Deliver frame**.

## What happens when delivery fails?

The phone needs connectivity to load the page and reach the receiver. If the connection drops after the page loads, the operator can retry from the same tab.

The receiver verifies the signature against the instrument's enrolled public key. It then uses the instrument ID and sequence number together to identify the batch. An identical retry returns the original receipt time. A different valid payload using the same sequence triggers a conflict and leaves the stored record intact. This handles a common failure case where the collector saves a packet but the phone loses the acknowledgement.

Sequence numbers also expose gaps. If batches 1 and 3 arrive, the receiver's history command flags batch 2 as missing. The operator can replay batch 2 from the Pi's outbox. Once it arrives, the gap disappears. A missing final batch remains invisible until a later sequence arrives.

## AWS architecture

Each receiver currently trusts one enrolled instrument public key. The AWS SAM template defines an API Gateway HTTP API, a Python Lambda function and a DynamoDB table. Lambda runs the same verification code as the laptop receiver. DynamoDB accepts a new record only if its instrument and sequence key is unused. If two copies arrive at once, the second request reads the stored record and compares the full packet body before reporting a duplicate or conflict.

We validated the template with AWS SAM CLI and tested the Lambda handler locally against emulated DynamoDB. The test confirmed that two deliveries produced one stored item and that a conflicting write was rejected.

## Hardware results and limits

On a Raspberry Pi 4 Model B, we captured eight readings in 4.01 seconds. Processor temperature ranged from 40.89 to 41.87 °C and CPU utilization from 0% to 1%. The phone delivered the same packet twice, 28 seconds apart. The laptop verified the signature and retained one SQLite record. A separate CLI test rejected an altered packet.

The hardware test used an SSH terminal to display the QR and local Wi-Fi for delivery. The prototype measures logger health. Testing at a winter monitoring site with a directly attached display and a live AWS receiver remains future work. The signature protects integrity, while anyone who sees the QR can read its contents.

## Tools and credits

OpenAI ChatGPT and Codex assisted with design, implementation, testing, documentation and demo production. Library credits are in ATTRIBUTION.md.
