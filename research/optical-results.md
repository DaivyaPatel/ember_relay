# Optical transfer evidence

## Physical run

A Raspberry Pi 4 Model B produced sequence 1, reference `1976050afcac`. The QR was displayed over SSH. A phone delivered the packet to a laptop receiver on local Wi-Fi. The receiver recorded STORED at 22:41:38 and DUPLICATE at 22:42:06. The persistent inbox contained one record. These observations cover delivery and replay, not a measured camera scan rate.

| Elapsed ms | Processor °C | CPU % |
| ---: | ---: | ---: |
| 502 | 41.38 | 1 |
| 1003 | 41.87 | 1 |
| 1504 | 40.89 | 0 |
| 2005 | 41.38 | 0 |
| 2506 | 41.38 | 0 |
| 3008 | 41.38 | 0 |
| 3509 | 41.87 | 0 |
| 4010 | 41.87 | 0 |

## Generated QR images

On Windows, headless Chrome rendered eight synthetic signed batches containing 1, 2, 4, 8, 12, 16, 24 and 32 samples. Each QR uses error correction M and a four-module border. ZXing decoded the PNG at each scale. A pass requires an exact URL match including the signed fragment.

| Pixels per module | Exact matches | Attempts |
| ---: | ---: | ---: |
| 3 | 8 | 8 |
| 5 | 8 | 8 |
| 8 | 8 | 8 |

Run the README build, then `npm ci` and `npm test` with Chrome installed. Each run generates a fresh test key. These 24 software cases exclude blur, glare, angle, camera focus and display scaling. Use the [operator protocol](operator-scoring.md) for a separate physical study.
