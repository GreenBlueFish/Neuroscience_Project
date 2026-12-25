"""Seeds that depend only on the run seed, the item and the field."""

import hashlib


def make_seed(run_seed: int, path: str, field: str) -> int:
    text = f"{run_seed}|{path}|{field}".encode("utf-8")
    return int.from_bytes(hashlib.blake2b(text, digest_size=8).digest(), "little")
