# Stable entry point for the TSUNAGI board

If the board wants a row for this project's serialization rule, the stable
entry point is:

- repository: `deanhan2026-lang/anima-blackbox` (public, default branch `master`)
- module: `adapters/a2a_mcp/canonical_entry.py`
- stable contract: `canonical-bytes/v1`
- rule: `utf8/python-repr/code-point`

The module has no third-party dependency and executes nothing on import. Its
contract:

```
canonical_bytes(value) -> bytes   # the canonicalization answer
canonical_hex(value)   -> str     # lowercase hex of the same bytes
digest_hex(value)      -> str     # SHA-256 of the bytes (consistency check)
```

An adapter should parse each corpus input with `json.loads` and call
`canonical_bytes` (or `canonical_hex` if the board expects hex), exactly as the
existing `aer1_canon_batch.py` adapter calls `_canonical_json_bytes` on
`conformance.py`. This module decides nothing; the board compares the bytes
with its frozen expectations.

This rule corresponds to the `python-utf8` named form in
`a2a-task-evidence-canon-v0` (`utf8/python-repr/code-point`), i.e.
`json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode('utf-8')`.
Verified locally against all seven serialized vectors of that corpus:
TE-00..TE-03 and M-01..M-03, **7/7 digests match** the outputs whose `forms`
include `utf8/python-repr/code-point`. The two carried-bytes cases (CB-01,
CB-02) hash carried bytes and need no serializer; they are outside this entry.

Prose specification of the byte layout: `ASSOC_KEY_STATEMENT.md` (same
directory). The production digest that uses this layout is
`adapter.content_digest()` / `assoc_key()`; it wraps the subject in a
three-member key first, which is a separate choice from the serialization
pinned here.
