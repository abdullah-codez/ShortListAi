"""Node ids (DOCUMENT_MODEL.md → IDs).

Ingest assigns hierarchical ids (`header`, `c1`, `s1`, `s2.e1`, `s2.e1.b3`, `s4.r2`, and
`s1.p1` for paragraphs, D-49). Nodes created later get `n_<ulid>`. Ids never change and are never
reused, so new ids are random rather than counters.
"""

import os
import time

_CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def ulid() -> str:
    """A 26-character ULID: 48-bit millisecond timestamp + 80 random bits, Crockford base32."""
    value = (int(time.time() * 1000) << 80) | int.from_bytes(os.urandom(10), "big")
    chars = []
    for _ in range(26):
        value, rem = divmod(value, 32)
        chars.append(_CROCKFORD[rem])
    return "".join(reversed(chars))


def new_node_id() -> str:
    return f"n_{ulid()}"
