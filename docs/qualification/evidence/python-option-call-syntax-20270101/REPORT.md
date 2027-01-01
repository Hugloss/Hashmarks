# Exact Python option-call syntax and paired-option qualification

2027-01-01; source parent PR #821 corrected tree
`4231d26b22d732c8121e893f757accc5cfba9a73`. Public dogfood corpus
`d7501b22631c301da5ceac225cf24d37c7b497ac`; same lexical v30 warm
state in both arms. No index change. Python 3.11.18, native SDK MCP 2.2.0,
two CPU cores, local tiktoken 0.14 o200k_base estimates (not billed tokens).
Three alternating warm rounds for ten flagged controls plus a nonexistent
flag; direct CLI and actual native stdio MCP. Cold setup excluded.

## Real incorrect first locator and repair

A valid Click 8.5.0 command contains a paired
`@click.option("--shout/--no-shout", default=False)`. Actual Click
invocations produced HELLO and hello respectively. Two quoted decoy
constants in another file outranked the actual declaration in the older
native find (limit 2) for both flags. An imported alias `from click import
option as flag` with `@flag("--enabled/--no-enabled", ...)` produced ON/OFF
at runtime, but was also ranked behind the decoy. Direct syntax now ranks
the actual source first and test path second for all three requested flags.
Fixtures are preserved as text. No runtime binding is inferred by the
Hashmarks receipt: direct AST string argument context, source coordinates
and optional source-ordered import alias are qualified, with
`runtime_binding: unestablished`. A spelling alone, dynamic expression,
rebound or shadowed imported alias is not upgraded to resolved runtime
argument authority. Typer was not installed or runtime-qualified.

The source-only AST prefilter leaves the unrequested scoped-source
packet byte-identical to the old producer; explicit context observes the
same three admitted source members and six occurrences, no additional
source reads. Context applies only to Python non-test paths, not all
occurrences or test execution. LF physical line/Unicode codepoint and
Python syntax UTF-8 byte coordinates remain distinct; BOM/bare CR and
Unicode tests cover conversion.

## Public corpus controls

| Native transport, positive only | Old median ms | New median ms | Old estimated output tokens | New estimated output tokens | Oracle matches |
|---|---:|---:|---:|---:|---:|
| CLI (30 per arm) | 548.88 | 581.89 | 816.5 | 896.5 | 30/30 both |
| MCP (30 per arm) | 64.71 | 100.38 | 815.5 | 895.5 | 30/30 both |

Three nonexistent flag requests in each arm returned zero results;
negative repository authority remains inadmissible. New positive
packets have 30/30 actual direct-call syntax rows, older ones 0/30.
The positive source/test location oracle is independent AST/source
inspection, frozen before P2 measurements, not inferred from product
results. These results explicitly retain additional latency and size on
previously successful lookups; the benefit is decoy discrimination and
clearer first-response qualification, not universal speed.

Natural-language bounded task evidence retained the named --plain
source/test witnesses. An initially rejected two-option projection
included only two source rows and omitted both test paths because the
old 3,072-byte group cap no longer fit syntax context. Compacting just
the syntax range still needed 3,110 bytes after dropping excerpts; the
final two-anchor bound is 3,584 bytes, preserving full syntax facts and
both source/test pairs in the actual native --result-mode/--per-role
query (3,505 bytes). Existing single-anchor 2,048-byte group unchanged.
The initial incomplete and final corrected packets are retained.
This does not turn a spelling witness into unique binding, test coverage,
or negative evidence.

## Reproduction

The native CLI and MCP probe scripts and oracle are retained. Reconstruct
raw receipts from receipt-manifest.json using ordered base64 parts and
zlib; compare SHA256 and byte count. CLI/MCP receipt lists include all
observations (including nonexistent flag); CLI includes ordinary rg
comparison. Actual scoped observer old/default/context packets include the
three source-read paths. Native output token estimates use
`len(tiktoken.get_encoding("o200k_base").encode(text, disallowed_special=()))`
per stdout or MCP text field, never an estimate of actual model usage.
The source and native test fixture controls do not establish host-delivered
MCP behavior or uncoached model preference.
