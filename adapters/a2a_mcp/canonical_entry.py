# -*- coding: utf-8 -*-
"""Stable entry point for cross-repository canonicalization checks.

Purpose
-------
Expose the byte serialization used by this project's `content_digest()` as a
small, stable, dependency-free function that a third party can load from this
repository's head and call on parsed JSON inputs, WITHOUT importing or
executing the production adapter. It is the counterpart to the statement in
`ASSOC_KEY_STATEMENT.md`: that document pins the byte layout in prose; this
module makes the same layout callable.

The rule implemented here is `utf8/python-repr/code-point` in the TSUNAGI
`a2a-task-evidence-canon-v0` corpus, i.e. `json.dumps(value, sort_keys=True,
separators=(',', ':'), ensure_ascii=False).encode('utf-8')` -- Python's
default float repr, UTF-8 bytes (no \\uXXXX escaping), member names sorted by
Unicode code point at every object level.

STABLE CONTRACT (do not change without a version bump):
    canonical_bytes(value) -> bytes
        Serialize a parsed JSON value to the pinned bytes above.
    canonical_hex(value) -> str
        Lowercase hex of canonical_bytes(value), for adapters that answer in
        hex. Never returns the digest.
    digest_hex(value) -> str
        SHA-256 of canonical_bytes(value), lowercase bare hex. This is the
        value `content_digest()` computes; it is provided only so a caller can
        check consistency, not as the canonicalization answer.

An adapter should call canonical_bytes / canonical_hex on each parsed input
and let the board compare the bytes against its frozen expectations. The
board scores; this module decides nothing.

No network, no credentials, no imports beyond the standard library.
"""
from __future__ import annotations

import hashlib
import json

STABLE_CONTRACT = 'canonical-bytes/v1'
RULE = 'utf8/python-repr/code-point'


def canonical_bytes(value) -> bytes:
    """Serialize a parsed JSON `value` to this project's pinned bytes.

    - member names sorted by Unicode code point, recursively (Python
      sort_keys=True);
    - compact separators, no whitespace;
    - ensure_ascii=False (non-ASCII emitted as UTF-8, not \\uXXXX);
    - UTF-8 encoding.
    """
    return json.dumps(value, sort_keys=True, separators=(',', ':'),
                      ensure_ascii=False).encode('utf-8')


def canonical_hex(value) -> str:
    """Lowercase hex of `canonical_bytes(value)` -- the canonicalization answer."""
    return canonical_bytes(value).hex()


def digest_hex(value) -> str:
    """SHA-256 of the pinned bytes, lowercase bare hex (= content_digest)."""
    return hashlib.sha256(canonical_bytes(value)).hexdigest()


if __name__ == '__main__':
    # Minimal self-check, no external files. A non-ASCII sample proves the
    # UTF-8 (not \\uXXXX) branch; an ASCII sample is the A2A #2576 positive
    # vector whose python-utf8 digest is pinned as 44539bed... in TSUNAGI.
    # Non-ASCII: the UTF-8 bytes of 报表 must appear, not \u62a5\u8868 escapes.
    sample_hex = canonical_hex({'path': '/报表/q3.csv'})
    assert sample_hex == '7b2270617468223a222fe68aa5e8a1a82f71332e637376227d', sample_hex
    print('contract=%s rule=%s' % (STABLE_CONTRACT, RULE))
    print('canonical_bytes(obj) -> bytes; feed parsed JSON, not text')
