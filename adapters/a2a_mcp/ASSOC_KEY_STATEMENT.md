# `assoc_key()` construction statement

Version: 2026-12-08. This document states the byte layout for the `assoc_key()`
input and the digest derived from it, so that a third party can reimplement the
construction from the statement alone, without importing or executing any
anima code. It is written in response to the independent-recompute request in
A2A issue #2576: two vectors (`join-pass-03`, `join-fail-05`) could not be
counted as independently verified because their expected values depended on
`adapter.content_digest`, and the recomputer declined to run our code.

## 1. The association key

`assoc_key(protocol, action_key, subject)` is exactly a JSON object with three
members, all strings or JSON values as given:

```json
{
  "protocol":   "<protocol string>",
  "action_key": "<action identifier string>",
  "subject":    <the caller-supplied subject, any JSON value>
}
```

- The member set is closed: these three and only these three.
- The `subject` is the value passed by the caller, unchanged. When a caller
  supplies a `subject`, the `declared`/`observed` payload is *not* included.
- Deliberately excluded from the key: `agent_id`, `authority_level`, `outcome`,
  `occurred_at`, `extra`, `claimed`, `observed`, `channel`, `scope_ref`,
  adapter name and version. These differ between the claim and action ledgers
  by construction; including them would prevent the two sides from joining.

## 2. Pre-image and digest

Serialize the key object with all of:

1. Object members sorted by **Unicode code point** at **every** object level,
   recursively (Python `json.dumps(..., sort_keys=True)` has this behaviour;
   do not substitute a UTF-16-code-unit order such as RFC 8785 JCS);
2. Compact separators: no whitespace, `,` between members, `:` between a
   member name and its value;
3. `ensure_ascii=False` — non-ASCII characters are emitted as UTF-8 bytes,
   **not** `\uXXXX` escapes;
4. UTF-8 encoding of the resulting string;
5. Digest = SHA-256 over those exact bytes, rendered as lowercase bare hex.

In Python, the whole construction is:

```python
raw = json.dumps(key, sort_keys=True, separators=(',', ':'),
                 ensure_ascii=False).encode('utf-8')
digest = hashlib.sha256(raw).hexdigest()
```

## 3. Worked vector: `join-pass-03`

Inputs:

```
protocol   = "mcp"
action_key = "write_file"
subject    = {"tool": "write_file",
              "arguments": {"path": "/报表/q3.csv"}}
```

Pre-image (UTF-8, **114 bytes** — verified by encoding the object above, not estimated):

```json
{"action_key":"write_file","protocol":"mcp","subject":{"arguments":{"path":"/报表/q3.csv"},"tool":"write_file"}}
```

Digest (lowercase bare hex):

```
c2b28a6f770d1ae2522c3a1126081a07f8b84988600e2c1dbcf7ce70093b629d
```

The same key is used by both the claim and the action event, so the join
assertion `claim.content_digest == action.content_digest` holds; the role
fields (`authority_level`, `outcome`, `agent_id`, `occurred_at`) are recorded
on each event but never enter the digest.

## 4. Worked vector: `join-fail-05`

**Important scope note.** This vector does *not* use `assoc_key()`. Its two
values are the digest of the **bare subject** under step 2's serialization,
i.e. `content_digest(subject)` with no `protocol`/`action_key` wrapper. It is
published in the same set because it tests the same join property at the
subject level, but it must not be recomputed with the wrapper from section 1.
(Recording this explicitly matters: an earlier draft of this statement
 mistakenly implied the wrapper applied here, which would not reproduce.)

Inputs differ only in the subject path:

- A: `subject = {"tool": "w", "arguments": {"path": "a.txt"}}`
- B: `subject = {"tool": "w", "arguments": {"path": "b.txt"}}`

Pre-images (bare subject, compact code-point order, ensure_ascii=False):

```json
{"arguments":{"path":"a.txt"},"tool":"w"}
{"arguments":{"path":"b.txt"},"tool":"w"}
```

Expected digests (from the published vector file, independently reproducible
from those pre-images):

```
value_a = 6a7301c9bdf38fead1626f5568ee73dc7f6a7c9774338be9b2a6f862cf2c22bf
value_b = 72b884efec0f1e6e693dea1367e5111182dfe53473fdc302cb96452fcd378c83
```

The MUST-FAIL assertion is `value_a != value_b`. A distinct subject must not
join. The mutation probe flips B's subject back to A's and checks that the
value converges to `value_a`.

## 5. Scope and non-claims

- This statement pins the *input construction and digest* only. It does not
  claim the key is a cross-system join key: under AER-1's `metadata_hash` or
  the CPB `jcs` token the same logical content yields a different digest. The
  safe cross-system joins remain the carried-bytes commitments.
- The pre-image was computed from the construction above and verified against
  the production function; a recomputer should derive it independently from
  this statement and report any mismatch rather than adopting our value.
