# Ember Relay | Signed telemetry for disconnected winter monitoring stations

## The problem

A winter air-quality station stops reporting. A technician reaches the site and finds that the Raspberry Pi running the logger is still on, but the network link is down. How can they bring back a trustworthy record of the logger's condition without connecting it to another network?

Ember Relay uses the instrument's display as a data channel. A phone scans a QR code containing a complete, signed batch of measurements. The technician can then deliver the batch to a collector that the Pi cannot reach directly.

## From sensor readings to a QR code

The Pi samples processor temperature from Linux's thermal interface and calculates CPU utilization from changes in the counters in `/proc/stat`. It records elapsed time for each sample so the receiver can reconstruct the trace even when sampling intervals vary.

The E1 binary format uses a 27-byte header for the format marker, instrument identifier, sequence number, capture start time and sample count. Each reading adds five bytes. Two record elapsed milliseconds, two store temperature in hundredths of a degree Celsius, and one stores CPU utilization as a percentage. Eight readings therefore occupy 67 bytes before signing.

The Pi signs the batch using ECDSA P-256 with SHA-256 and saves it in a local SQLite outbox before displaying the QR code. If a scan fails, the operator can redisplay the original signed batch without taking new measurements or assigning a new sequence number.

## What happens when delivery fails?

The phone opens a delivery page and sends the signed packet when the operator taps Deliver frame. The phone needs connectivity to load the page and reach the receiver. If the connection drops after the page loads, the operator can retry from the same tab.

The receiver verifies the signature against the instrument's enrolled public key. It then uses the instrument ID and sequence number together to identify the batch. An identical retry returns the original receipt time. A different valid payload using the same sequence triggers a conflict and leaves the stored record intact. This handles a common failure case where the collector saves a packet but the phone loses the acknowledgement.

## AWS architecture

The AWS SAM template defines an API Gateway HTTP API, a Python Lambda function and a DynamoDB table. Lambda runs the same verification code as the laptop receiver. A conditional DynamoDB write prevents a retry from overwriting an existing batch.

We validated the template with AWS SAM CLI and tested the Lambda handler locally against emulated DynamoDB. The test confirmed that two deliveries produced one stored item and that a conflicting write was rejected.

## Hardware results and limits

On a Raspberry Pi 4 Model B, we captured eight readings in 4.01 seconds. Processor temperature ranged from 40.89 to 41.87 °C and CPU utilization from 0% to 1%. The phone delivered the same packet twice, 28 seconds apart. The laptop verified the signature and retained one SQLite record. A separate CLI test rejected an altered packet.

The hardware test used an SSH terminal to display the QR and local Wi-Fi for delivery. The prototype measures logger health. Testing at a winter monitoring site with a directly attached display and a live AWS receiver remains future work. The signature protects integrity, while anyone who sees the QR can read its contents.

## Tools and credits

OpenAI ChatGPT and Codex assisted with design, implementation, testing, documentation and demo production. Library credits are in ATTRIBUTION.md.
