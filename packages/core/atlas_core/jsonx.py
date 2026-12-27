"""JSON in one place, so the library behind it can be swapped.

msgspec rather than orjson: at the time of writing every orjson release carries unpatched
memory-safety advisories (CVE-2026-111182, -111186, -111189, -120506), and this code parses provider data.
"""

import msgspec

DecodeError = msgspec.DecodeError
_encoder = msgspec.json.Encoder(enc_hook=str)
_decoder = msgspec.json.Decoder()

dumps = _encoder.encode
loads = _decoder.decode
