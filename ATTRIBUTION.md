# Ember Relay credits and release checklist

The terminal archive includes python-qrcode 8.2 (BSD license). The wheel metadata and license travel with the archive. E1 uses cryptography and the Python standard library. Browser tests use Playwright and ZXing WASM.

## Suggested disclosure for the writeup

OpenAI ChatGPT and Codex assisted with planning, implementation, test design,
debugging, Hindi interface drafts and documentation. A supplied research brief and local Python experiment informed the problem
framing and comparison design. The project uses synthetic records.
The AWS deployment demonstrated the authenticated health endpoint.
The reservation, receipt and outage results were measured locally using
an emulated cloud service. No field study has been completed.

Before submitting, add any other tools, contributors or source credits the
team used. Keep the supplied brief, experiment and their screenshots out of
the release unless the contributor and reuse rights have been confirmed.
Credit the source privately by the agreed name if required and obtain a
publishable acknowledgement before quoting it.

## Browser distribution

The locked browser inputs below were checked against esbuild metadata.
Both build commands append license text to the generated JavaScript,
including the script embedded in the optical HTML. Preserve these comments
when hosting, bundling or copying the desk wheel.

| Component | Use | Notice to retain |
| --- | --- | --- |
| React, React DOM, scheduler | Staff and desk interfaces | MIT copyright and permission text |
| qrcode and dijkstrajs | In-browser QR generation | MIT notices for both |
| zxing-wasm | Barcode reader in both builds | MIT wrapper notice |
| ZXing-C++ and ZXingWasm.cpp | Reader WebAssembly | Apache 2.0 license, applicable notices and identification of changes if modified |

The WASM reader is embedded unchanged. The project generates codes with
qrcode. The upstream WASM project also lists Zint for writing barcodes.
Recheck the BSD-3-Clause notices if distributing its writer or full build.
See [upstream licenses](https://github.com/Sec-ant/zxing-wasm#licenses).
The Apache text is read from the installed TypeScript distribution at build
time. Neither TypeScript nor the build tools are shipped as browser code.

## Dependency scope

The review covered 163 package entries in [package-lock.json](package-lock.json).
Declared licenses include MIT, ISC, Apache-2.0, BSD-2-Clause, BSD-3-Clause and
BlueOak-1.0.0. For build tools such as esbuild, ESLint, TypeScript, Prettier
and Playwright, retain their own notices if redistributing their code.
No node_modules tree or browser binary is part of the source release.

The [Python requirements](requirements/) contain 25 direct and transitive
pins across the core, camera and smoke lockfiles. Use the original wheels
with their license directories. Preserve attribution and disclaimers for
MIT, ISC and BSD packages. Keep Apache license and applicable notices,
PSF terms, and MPL-covered source availability where applicable. Check
native library notices inside wheels separately before repackaging.

| Scope | Packages and intended use |
| --- | --- |
| Core | cryptography, cffi and pycparser support signing. typing_extensions, colorama, iniconfig, mypy, mypy_extensions, packaging, pathspec, pluggy, Pygments, pytest, ruff, setuptools and wheel support builds and checks. Preserve the pathspec MPL-2.0 terms if redistributed. |
| Camera checks | NumPy, opencv-python-headless and pyzbar support local image tests. Keep their native notices. ZBar is a separate LGPL dependency. Avoid copying DLLs into releases. |
| AWS checks | awscrt, botocore, jmespath, python-dateutil, tzdata and urllib3 support the signed probe. AWS CLI and SAM CLI are operator tools. |
| Optional runtime and emulation | FastAPI and Uvicorn serve the desk. HTTPX, boto3 and Moto support local tests. These additional installations have their own dependencies outside the three locks. Retain upstream licenses if packaging an environment. |

## Demo assets

Use the project's interface, synthetic QR fixtures, original narration,
and results tables with environment labels. The interface uses system
fonts and CSS shapes. No external photos, music, video, icons or font files
were found in the tracked asset inventory. Do not add stock footage,
soundtracks or third-party logos without checking rights and attribution.
Use only your own redacted capture of AWS usage. Keep account identifiers,
session data, private records and reusable codes out of the video.
Recheck final footage and any new assets before publication.
