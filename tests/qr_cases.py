"""Generate eight signed E1 URLs and rasterize each at three resolutions."""

import json
from importlib import import_module

from cryptography.hazmat.primitives.asymmetric import ec

from relay.packet import Frame, Reading, identity, public_bytes

qr = import_module("qrcode")
key = ec.generate_private_key(ec.SECP256R1())
node = identity(public_bytes(key.public_key()))
for seq, n in enumerate((1, 2, 4, 8, 12, 16, 24, 32), 1):
    batch = Frame(
        node,
        seq,
        1234567890000,
        tuple(Reading(500 * (i + 1), 4200 + i, i) for i in range(n)),
    )
    url = "http://127.0.0.1:18787/#" + batch.sign(key)
    code = qr.QRCode(border=4, error_correction=qr.constants.ERROR_CORRECT_M)
    code.add_data(url, optimize=0)
    print(json.dumps([url, code.get_matrix()]))
