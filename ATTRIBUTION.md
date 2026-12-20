# Ember Relay credits

OpenAI ChatGPT and Codex assisted with design, implementation, testing, documentation and demo production.

## Software

| Component | Role | License or source |
| --- | --- | --- |
| Python and SQLite | Capture, HTTP receiver and durable storage | Python Software Foundation license and SQLite public domain |
| python-qrcode 8.2 | QR generation in the instrument archive | BSD, bundled with wheel notices |
| cryptography | P-256 signing, key serialization and verification | Apache-2.0 or BSD-3-Clause |
| cffi and pycparser | Python dependencies for the Lambda package | MIT and BSD-3-Clause |
| AWS SAM CLI and Boto3 | Template validation and DynamoDB access | Apache-2.0 |
| Moto | Local DynamoDB emulation | Apache-2.0 |
| Playwright Core | Browser automation | Apache-2.0 |
| zxing-wasm and ZXing-C++ | Software QR decoding | MIT wrapper and Apache-2.0 decoder |

The portable archive includes the QR wheel's license metadata. The Lambda build includes the native dependency wheels and their notices. The phone page uses system fonts and browser APIs.

## Data and materials

The physical measurements came from a Raspberry Pi 4 test. Browser and integrity tests use generated fixtures. A supplied research brief and a local Python experiment informed early project planning. Neither is distributed here.
