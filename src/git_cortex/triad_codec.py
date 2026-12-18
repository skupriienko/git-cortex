"""Pure-stdlib zero-dependency Triad wire codecs for git-cortex (`v0.3.0`).

Provides opt-in wire encoders/decoders and verifiers across five formats while
keeping plain Markdown and JSON as universal defaults (`dependencies = []`):

- ``markdown`` / ``json``: Human-readable and standard JSON defaults (<= 8,000 chars).
- ``quipu`` (``QUIPU/2.1``): Columnar ``@table(...)`` + ``^count``/``^sum`` +
  ``=~`` SHA-256 knot provenance/ledger serialization (``dump_quipu`` / ``parse_quipu``).
- ``qloom`` (``QLOOM/2.0``): 6-plane algebraic state with ``@weave`` Kahn-DAG
  Bernstein-disjoint swarm scheduling (``W_i ∩ W_j = ∅``) bounded to ``<= 8,000`` chars.
- ``syntex`` (``SYN-TEX/4.0``): Clean 100%-English software-engineering L0/L1
  symbolic header (``!0: ...``) paired with lossless L2 Git blob pointers.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections import deque
from dataclasses import dataclass
from typing import Any

from git_cortex.models import MAX_OUTPUT_CHARS

SUPPORTED_FORMATS: tuple[str, ...] = ("markdown", "json", "quipu", "qloom", "syntex")

QUIPU_VERSION = "QUIPU/2.1"
QUIPU_SCHEMA_URI = "https://github.com/skupriienko/git-cortex/schemas/v1"
QUIPU_SCHEMA_DIALECT = "json-schema-2020-12"
QLOOM_VERSION = "QLOOM/2.0"
SYNTEX_VERSION = "SYNTEX/4.0"

MAX_QUIPU_DEPTH = 32
MAX_ALIAS_EXPANSIONS = 1_024
MAX_SYNTEX_HEADER_CHARS = 250

_BARE_KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.\-]*$")
_RESERVED_BARE = frozenset({"true", "false", "null", "_"})
_VALID_COL_TYPES = frozenset(
    {"any", "str", "int", "float", "bool", "str?", "int?", "float?", "bool?"}
)
_TABLE_HEAD_RE = re.compile(r"^@table\(([^)]*)\)(?:\s+(.*?))?\s*\{$")
_WEAVE_HEAD_RE = re.compile(r"^@weave(?:\s+mode=(share|inherit))?\s*\{$")
_SEAL_LINE_RE = re.compile(
    r'^=~\s+knot="([^"]+)"\s+sha256="([0-9a-f]{64})"\s+reconciled=(true|false)$'
)
_SHELL_WRAPPER_RE = re.compile(r"\$\(|`|\b(?:sh|bash|zsh|dash|cmd|powershell)\s+(?:-c|/c)\b")
_SHELL_META_RE = re.compile(r"[;|&$`><\n\r]")

# Clean 100%-English SWE core lexicon for SYN-TEX/4.0 L0/L1 headers.
ENGLISH_SWE_LEXICON: dict[str, str] = {
    "!G0": "Gate-0 PII and secret check",
    "!V0": "Verbatim UTF-8 Git blob invariant",
    "!C0": "Compare-and-swap reftable transaction",
    "!M0": "Read-only SQLite cache mode",
    "!B0": "Bernstein disjoint write set",
    ";M0": "Memory drawer store",
    ";M1": "Memory recall search",
    ";M2": "Agent diary log",
    ";K0": "Bitemporal KG triple",
    ";K1": "KG point-in-time as-of query",
    ";K2": "KG timeline audit",
    ";K3": "KG fact invalidation",
    ";T0": "Tunnel associative edge",
    ";T1": "2-hop PPR walk",
    ";F0": "Cowan working-memory slot switch",
    ";S0": "NREM/REM sleep consolidation",
    ";C0": "SQLite FTS5 porter index",
    ";V0": "Optional int8 dense vector sidecar",
    ";R0": "Git reftable ref storage",
    ";W0": "QLOOM Kahn-DAG wave schedule",
    ";Q0": "QUIPU Merkle knot seal",
    ";X0": "Code-blob HEAD staleness check",
    ";P0": "MemPalace RO keyset migration",
    ";N0": "Multi-format transcript miner",
    ";U0": "L0/L1 wake-up brief",
    "#A0": "Architecture decision record",
    "#B0": "Bug root-cause trace",
    "#P0": "Performance latency budget",
    "#S0": "Security boundary invariant",
    "#T0": "Regression and property test",
    "#E0": "Benchmark recall vs QA firewall",
    "MQ0": "Lossless L2 blob pointer",
    "ZK0": "Zeigarnik open-loop state",
    "EP0": "Epigenetic recall weight",
    "FS0": "FSRS spaced-repetition state",
    "UUU": "Verified invariant closure",
}
_ENGLISH_SWE_REVERSE: dict[str, str] = {v.lower(): k for k, v in ENGLISH_SWE_LEXICON.items()}


def _sha256_knot(body: str, prefix: str) -> tuple[str, str]:
    digest = hashlib.sha256(body.encode("utf-8")).hexdigest()
    return f"{prefix}-{digest[:12]}", digest


def _validate_safe_text(text: str, *, label: str) -> None:
    if "\x00" in text:
        raise ValueError(f"{label} payload must not contain NUL bytes")


# ---------------------------------------------------------------------------
# QUIPU/2.1 pure-stdlib codec (dump_quipu / parse_quipu / verify_quipu)
# ---------------------------------------------------------------------------


def _q_key(key: str) -> str:
    _validate_safe_text(key, label="QUIPU/2.1")
    if _BARE_KEY_RE.match(key) and key not in _RESERVED_BARE:
        return key
    return json.dumps(key, ensure_ascii=False)


def _q_scalar(val: Any) -> str:
    if val is None:
        return "_"
    if isinstance(val, bool):
        return "true" if val else "false"
    if isinstance(val, int):
        return str(val)
    if isinstance(val, float):
        if not math.isfinite(val):
            raise ValueError(f"Non-finite float {val!r} unsupported in QUIPU/2.1")
        return repr(val)
    if isinstance(val, str):
        _validate_safe_text(val, label="QUIPU/2.1")
        return json.dumps(val, ensure_ascii=False)
    raise ValueError(f"Unsupported QUIPU scalar type: {type(val).__name__}")


def _is_scalar(val: Any) -> bool:
    return val is None or isinstance(val, (bool, int, float, str))


def _infer_col_type(values: list[Any]) -> str:
    has_null = any(v is None for v in values)
    non_null = [v for v in values if v is not None]
    if not non_null:
        return "any"
    kinds: set[str] = set()
    for v in non_null:
        if isinstance(v, bool):
            kinds.add("bool")
        elif isinstance(v, int):
            kinds.add("int")
        elif isinstance(v, float):
            kinds.add("float")
        elif isinstance(v, str):
            kinds.add("str")
        else:
            return "any"
    if len(kinds) == 1:
        base = next(iter(kinds))
        return f"{base}?" if has_null else base
    if kinds == {"int", "float"}:
        return "float?" if has_null else "float"
    return "any"


def _is_tabular_rows(items: list[Any]) -> bool:
    if not items or not all(isinstance(r, dict) for r in items):
        return False
    cols = tuple(items[0].keys())
    if not cols or len(cols) > 32:
        return False
    if not all(
        isinstance(k, str) and _BARE_KEY_RE.match(k) and k not in _RESERVED_BARE for k in cols
    ):
        return False
    return all(tuple(r.keys()) == cols and all(_is_scalar(v) for v in r.values()) for r in items)


def _format_quipu_table(rows: list[dict[str, Any]], indent: int) -> str:
    pad = " " * indent
    cols = list(rows[0].keys())
    col_specs: list[tuple[str, str]] = []
    for col in cols:
        col_specs.append((col, _infer_col_type([r[col] for r in rows])))
    col_sig = ", ".join(f"{name}:{ctype}" for name, ctype in col_specs)
    top_cords = [f"^count={len(rows)}"]
    for cname, ctype in col_specs:
        if ctype in ("int", "float"):
            total = sum(r[cname] for r in rows if not isinstance(r[cname], bool))
            top_cords.append(f"^sum({cname})={total}")
    tc_str = " ".join(top_cords)
    lines = [f"@table({col_sig}) {tc_str} {{"]
    for row in rows:
        cells = " | ".join(_q_scalar(row[c]) for c in cols)
        lines.append(f"{pad}  {cells}")
    lines.append(f"{pad}}}")
    return "\n".join(lines)


def _format_quipu_list(val: list[Any], indent: int, depth: int, *, auto_table: bool) -> str:
    if not val:
        return "[]"
    if auto_table and _is_tabular_rows(val):
        return _format_quipu_table(val, indent)
    if len(val) <= 4 and all(_is_scalar(x) for x in val):
        inline = "[" + ", ".join(_q_scalar(x) for x in val) + "]"
        if len(inline) <= 72:
            return inline
    pad = " " * indent
    lines = ["["]
    for idx, item in enumerate(val):
        comma = "," if idx < len(val) - 1 else ""
        rendered = _format_quipu_value(item, indent + 2, depth + 1, auto_table=auto_table)
        lines.append(f"{pad}  {rendered}{comma}")
    lines.append(f"{pad}]")
    return "\n".join(lines)


def _format_quipu_dict(val: dict[Any, Any], indent: int, depth: int, *, auto_table: bool) -> str:
    if not val:
        return "{}"
    pad = " " * indent
    lines = ["{"]
    for k, v in val.items():
        rendered = _format_quipu_value(v, indent + 2, depth + 1, auto_table=auto_table)
        lines.append(f"{pad}  {_q_key(str(k))}: {rendered}")
    lines.append(f"{pad}}}")
    return "\n".join(lines)


def _format_quipu_value(val: Any, indent: int, depth: int, *, auto_table: bool) -> str:
    if depth > MAX_QUIPU_DEPTH:
        raise ValueError(f"Nesting exceeds MAX_QUIPU_DEPTH ({MAX_QUIPU_DEPTH})")
    if isinstance(val, list):
        return _format_quipu_list(val, indent, depth, auto_table=auto_table)
    if isinstance(val, dict):
        return _format_quipu_dict(val, indent, depth, auto_table=auto_table)
    return _q_scalar(val)


def dump_quipu(
    data: Any,
    *,
    doc_id: str = "cortex.ledger",
    mode: str = "sealed",
    auto_table: bool = True,
    parent: str | None = None,
    tag: str | None = None,
    version: str = QUIPU_VERSION,
) -> str:
    """Serialize JSON-compatible Python data into sealed QUIPU/2.1 wire format."""
    if mode not in ("sealed", "lax"):
        raise ValueError(f"Unsupported QUIPU mode {mode!r}; expected 'sealed' or 'lax'")
    hdr_parts = [
        f"~= {version}",
        f"id={json.dumps(doc_id, ensure_ascii=False)}",
        f"mode={mode}",
        f"schema={json.dumps(QUIPU_SCHEMA_URI, ensure_ascii=False)}",
        f"dialect={json.dumps(QUIPU_SCHEMA_DIALECT, ensure_ascii=False)}",
    ]
    if tag:
        hdr_parts.append(f"tag={json.dumps(tag, ensure_ascii=False)}")
    if parent:
        hdr_parts.append(f"parent={json.dumps(parent, ensure_ascii=False)}")
    lines = [" ".join(hdr_parts), ""]
    if isinstance(data, dict) and data:
        for k, v in data.items():
            rendered = _format_quipu_value(v, 0, 1, auto_table=auto_table)
            lines.append(f"{_q_key(str(k))}: {rendered}")
    else:
        lines.append(_format_quipu_value(data, 0, 0, auto_table=auto_table))
    body = "\n".join(lines)
    _validate_safe_text(body, label="QUIPU/2.1")
    if mode == "sealed":
        knot, digest = _sha256_knot(body, "quipu")
        return f"{body}\n\n=~ knot={json.dumps(knot)} sha256={json.dumps(digest)} reconciled=true\n"
    return f"{body}\n"


@dataclass(frozen=True)
class _QTok:
    kind: str
    val: str
    line: int


def _strip_line_comment(line: str) -> str:
    in_str = False
    esc = False
    for idx, ch in enumerate(line):
        if esc:
            esc = False
            continue
        if ch == "\\" and in_str:
            esc = True
            continue
        if ch == '"':
            in_str = not in_str
            continue
        if ch == "#" and not in_str:
            return line[:idx]
    return line


def _scan_quipu_string(text: str, pos: int, line_no: int) -> tuple[str, int]:
    start = pos
    pos += 1
    esc = False
    while pos < len(text):
        c = text[pos]
        if c in ("\n", "\r"):
            raise ValueError(f"Line {line_no}: unterminated string literal")
        if esc:
            esc = False
        elif c == "\\":
            esc = True
        elif c == '"':
            pos += 1
            decoded = json.loads(text[start:pos])
            if not isinstance(decoded, str):
                raise ValueError(f"Line {line_no}: invalid string literal")
            return decoded, pos
        pos += 1
    raise ValueError(f"Line {line_no}: unterminated string literal")


_QUIPU_SINGLES: dict[str, str] = {
    "{": "LBRACE",
    "}": "RBRACE",
    "[": "LBRACK",
    "]": "RBRACK",
    "(": "LPAREN",
    ")": "RPAREN",
    ":": "COLON",
    ",": "COMMA",
    "|": "PIPE",
    "=": "EQ",
    "@": "AT",
    "~": "TILDE",
    "&": "AMP",
    "*": "STAR",
    "^": "CARET",
}
_QUIPU_NUM_RE = re.compile(r"-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?")


def _strip_comment(line: str) -> str:
    in_str = False
    escaped = False
    for idx, ch in enumerate(line):
        if escaped:
            escaped = False
        elif ch == "\\" and in_str:
            escaped = True
        elif ch == '"':
            in_str = not in_str
        elif ch == "#" and not in_str:
            return line[:idx]
    return line


def _scan_one_token(body: str, pos: int, line_no: int) -> tuple[_QTok | None, int, int]:
    ch = body[pos]
    n = len(body)
    if ch in (" ", "\t", "\r"):
        return None, pos + 1, line_no
    if ch == "\n":
        return _QTok("NL", "\n", line_no), pos + 1, line_no + 1
    if ch == "#":
        end = body.find("\n", pos)
        return None, (n if end < 0 else end), line_no
    if ch == '"':
        sval, next_pos = _scan_quipu_string(body, pos, line_no)
        return _QTok("STRING", sval, line_no), next_pos, line_no
    spacer_ok = body.startswith("---", pos) and (
        pos + 3 >= n or body[pos + 3] in (" ", "\t", "\r", "\n", "#")
    )
    if spacer_ok:
        return _QTok("SPACER", "---", line_no), pos + 3, line_no
    if ch in _QUIPU_SINGLES:
        return _QTok(_QUIPU_SINGLES[ch], ch, line_no), pos + 1, line_no
    m_num = _QUIPU_NUM_RE.match(body, pos)
    if m_num:
        raw_num = m_num.group(0)
        return _QTok("NUMBER", raw_num, line_no), pos + len(raw_num), line_no
    if ch.isalpha() or ch == "_":
        end = pos
        while end < n and (body[end].isalnum() or body[end] in ("_", ".", "-")):
            end += 1
        return _QTok("IDENT", body[pos:end], line_no), end, line_no
    raise ValueError(f"Line {line_no}: unexpected QUIPU token {ch!r}")


def _scan_quipu_tokens(body: str) -> list[_QTok]:
    tokens: list[_QTok] = []
    pos = 0
    line_no = 1
    n = len(body)
    while pos < n:
        tok, pos, line_no = _scan_one_token(body, pos, line_no)
        if tok is not None:
            tokens.append(tok)
    tokens.append(_QTok("EOF", "", line_no))
    return tokens


def _parse_quipu_header(lines: list[str]) -> tuple[int, dict[str, str]]:
    idx = 0
    while idx < len(lines) and (not lines[idx].strip() or lines[idx].strip().startswith("#")):
        idx += 1
    if idx >= len(lines) or not lines[idx].strip().startswith("~="):
        raise ValueError("QUIPU document must start with '~= QUIPU/...' header")
    hdr_line = lines[idx].strip()
    m_ver = re.match(r"^~=\s+(QUIPU/(?:1\.0|2\.0|2\.1))\b(.*)$", hdr_line)
    if not m_ver:
        raise ValueError(f"Invalid QUIPU header: {hdr_line!r}")
    hdr: dict[str, str] = {"version": m_ver.group(1)}
    for km in re.finditer(r'([A-Za-z_][A-Za-z0-9_]*)=("([^"]*)"|[^\s]+)', m_ver.group(2)):
        hdr[km.group(1)] = km.group(3) if km.group(3) is not None else km.group(2)
    return idx, hdr


def _strip_quipu_seal(lines: list[str], start_idx: int) -> tuple[int, tuple[str, str, bool] | None]:
    end_idx = len(lines)
    while end_idx > start_idx + 1:
        stripped = lines[end_idx - 1].strip()
        if stripped and not stripped.startswith("#"):
            break
        end_idx -= 1
    seal: tuple[str, str, bool] | None = None
    if end_idx > start_idx + 1 and lines[end_idx - 1].strip().startswith("=~"):
        seal_line = lines[end_idx - 1].strip()
        sm = _SEAL_LINE_RE.match(seal_line)
        if not sm:
            raise ValueError(f"Malformed QUIPU seal line: {seal_line!r}")
        seal = (sm.group(1), sm.group(2), sm.group(3) == "true")
        end_idx -= 1
        while end_idx > start_idx + 1 and not lines[end_idx - 1].strip():
            end_idx -= 1
    return end_idx, seal


def _split_header_and_seal(
    wire_text: str,
) -> tuple[dict[str, str], str, tuple[str, str, bool] | None]:
    _validate_safe_text(wire_text, label="QUIPU/2.1")
    lines = wire_text.splitlines()
    idx, hdr = _parse_quipu_header(lines)
    end_idx, seal = _strip_quipu_seal(lines, idx)
    body_with_header = "\n".join(lines[idx:end_idx])
    body_only = "\n".join(lines[idx + 1 : end_idx])
    if seal is not None:
        exp_knot, exp_sha = _sha256_knot(body_with_header, "quipu")
        if seal[0] != exp_knot or seal[1] != exp_sha or not seal[2]:
            raise ValueError("QLAW_01_MERKLE_SEAL: SHA-256 knot seal mismatch")
    elif hdr.get("mode", "sealed") == "sealed":
        raise ValueError("QLAW_01_MERKLE_SEAL: missing '=~' seal in sealed mode")
    return hdr, body_only, seal


def _check_cell_type(val: Any, col_type: str) -> bool:
    if col_type not in _VALID_COL_TYPES:
        raise ValueError(f"QLAW_03_COLUMN_TYPES: unknown column type {col_type!r}")
    if col_type == "any":
        return True
    nullable = col_type.endswith("?")
    base = col_type[:-1] if nullable else col_type
    if val is None:
        return nullable
    if base == "int":
        return isinstance(val, int) and not isinstance(val, bool)
    if base == "float":
        return (
            isinstance(val, (int, float))
            and not isinstance(val, bool)
            and math.isfinite(float(val))
        )
    if base == "bool":
        return isinstance(val, bool)
    return isinstance(val, str)


class _QuipuParser:
    def __init__(self, tokens: list[_QTok]) -> None:
        self.toks = tokens
        self.pos = 0
        self.anchors: dict[str, Any] = {}
        self.alias_expansions = 0
        self.table_count = 0

    def _cur(self) -> _QTok:
        return self.toks[self.pos]

    def _skip_nl(self) -> None:
        while self._cur().kind == "NL":
            self.pos += 1

    def _expect(self, kind: str) -> _QTok:
        tok = self._cur()
        if tok.kind != kind:
            raise ValueError(f"Line {tok.line}: expected {kind}, got {tok.kind} ({tok.val!r})")
        self.pos += 1
        return tok

    def _skip_decorators(self) -> str | None:
        anchor_name: str | None = None
        while self._cur().kind in ("AMP", "TILDE", "AT", "CARET"):
            if (
                self._cur().kind == "AT"
                and self.pos + 1 < len(self.toks)
                and self.toks[self.pos + 1].kind == "IDENT"
                and self.toks[self.pos + 1].val == "table"
            ):
                break
            kind = self._cur().kind
            self.pos += 1
            if kind == "AMP":
                anchor_name = self._expect("IDENT").val
            elif kind in ("TILDE", "AT"):
                self._expect("IDENT")
            else:
                self._expect("IDENT")
                if self._cur().kind == "EQ":
                    self.pos += 1
                    if self._cur().kind in ("STRING", "NUMBER", "IDENT"):
                        self.pos += 1
        return anchor_name

    def parse_document(self) -> Any:
        self._skip_nl()
        if self._cur().kind == "EOF":
            return {}
        if self._cur().kind in ("LBRACE", "LBRACK"):
            val = self._parse_value(0)
            self._skip_nl()
            self._expect("EOF")
            return val
        out: dict[str, Any] = {}
        while True:
            self._skip_nl()
            if self._cur().kind == "EOF":
                break
            key_tok = self._cur()
            if key_tok.kind not in ("IDENT", "STRING"):
                raise ValueError(f"Line {key_tok.line}: expected map key, got {key_tok.kind}")
            self.pos += 1
            anchor = self._skip_decorators()
            self._expect("COLON")
            val = self._parse_value(1)
            if anchor:
                self.anchors[anchor] = val
            if key_tok.val in out:
                raise ValueError(f"Duplicate QUIPU key: {key_tok.val!r}")
            out[key_tok.val] = val
        return out

    def _parse_number(self, raw: str) -> int | float:
        if any(c in raw for c in (".", "e", "E")):
            v = float(raw)
            if not math.isfinite(v):
                raise ValueError("QLAW_07_SAFETY_BOUNDS: non-finite float")
            return v
        return int(raw, 10)

    def _parse_scalar_tok(self) -> Any:
        tok = self._cur()
        if tok.kind == "STRING":
            self.pos += 1
            return tok.val
        if tok.kind == "NUMBER":
            self.pos += 1
            return self._parse_number(tok.val)
        if tok.kind == "IDENT":
            self.pos += 1
            if tok.val in ("_", "null"):
                return None
            if tok.val == "true":
                return True
            if tok.val == "false":
                return False
            raise ValueError(f"Line {tok.line}: bare identifier {tok.val!r} must be quoted")
        raise ValueError(f"Line {tok.line}: expected scalar, got {tok.kind}")

    def _parse_table_columns(self) -> list[tuple[str, str]]:
        self._expect("LPAREN")
        cols: list[tuple[str, str]] = []
        while self._cur().kind != "RPAREN":
            cname = self._expect("IDENT").val
            self._expect("COLON")
            ctype = self._expect("IDENT").val
            if self._cur().kind == "QMARK":
                self.pos += 1
                ctype += "?"
            elif (
                self.pos < len(self.toks) and self._cur().kind == "IDENT" and self._cur().val == "?"
            ):
                self.pos += 1
                ctype += "?"
            if ctype not in _VALID_COL_TYPES:
                raise ValueError(f"QLAW_03_COLUMN_TYPES: invalid column type {ctype!r}")
            cols.append((cname, ctype))
            if self._cur().kind == "COMMA":
                self.pos += 1
        self._expect("RPAREN")
        return cols

    def _parse_top_cords(self) -> list[tuple[str, str | None, float | int]]:
        cords: list[tuple[str, str | None, float | int]] = []
        while self._cur().kind == "CARET":
            self.pos += 1
            kind = self._expect("IDENT").val
            col: str | None = None
            if self._cur().kind == "LPAREN":
                self.pos += 1
                col = self._expect("IDENT").val
                while self._cur().kind != "RPAREN":
                    self.pos += 1
                self._expect("RPAREN")
            self._expect("EQ")
            val = self._parse_number(self._expect("NUMBER").val)
            cords.append((kind, col, val))
        return cords

    def _parse_table(self) -> list[dict[str, Any]]:
        self.table_count += 1
        self._expect("AT")
        kw = self._expect("IDENT").val
        if kw != "table":
            raise ValueError(f"Expected @table, got @{kw}")
        cols = self._parse_table_columns()
        cords = self._parse_top_cords()
        self._expect("LBRACE")
        rows: list[dict[str, Any]] = []
        while True:
            self._skip_nl()
            if self._cur().kind == "RBRACE":
                self.pos += 1
                break
            if self._cur().kind == "SPACER":
                self.pos += 1
                continue
            row_vals: list[Any] = []
            for idx, (cname, ctype) in enumerate(cols):
                if idx > 0:
                    self._expect("PIPE")
                val = self._parse_scalar_tok()
                if not _check_cell_type(val, ctype):
                    raise ValueError(
                        f"QLAW_03_COLUMN_TYPES: column {cname}:{ctype} rejected {val!r}"
                    )
                row_vals.append(val)
            if self._cur().kind == "PIPE":
                raise ValueError("QLAW_03_COLUMN_TYPES: extra cell in @table row")
            rows.append({c[0]: v for c, v in zip(cols, row_vals, strict=True)})
        self._verify_top_cords(cols, rows, cords)
        return rows

    def _verify_top_cords(
        self,
        cols: list[tuple[str, str]],
        rows: list[dict[str, Any]],
        cords: list[tuple[str, str | None, float | int]],
    ) -> None:
        col_names = {c[0] for c in cols}
        for kind, col, expected in cords:
            if kind == "count" and len(rows) != int(expected):
                raise ValueError(f"QLAW_02_TOP_CORD_ARITHMETIC: ^count={expected} != {len(rows)}")
            if kind == "sum" and col is not None:
                if col not in col_names:
                    raise ValueError(f"QLAW_02_TOP_CORD_ARITHMETIC: unknown column {col!r}")
                actual = sum(
                    r[col]
                    for r in rows
                    if isinstance(r[col], (int, float)) and not isinstance(r[col], bool)
                )
                if not math.isclose(float(actual), float(expected), rel_tol=1e-9, abs_tol=1e-9):
                    raise ValueError(
                        f"QLAW_02_TOP_CORD_ARITHMETIC: ^sum({col})={expected} != {actual}"
                    )

    def _parse_list(self, depth: int) -> list[Any]:
        self._expect("LBRACK")
        items: list[Any] = []
        while True:
            self._skip_nl()
            if self._cur().kind == "RBRACK":
                self.pos += 1
                return items
            items.append(self._parse_value(depth + 1))
            self._skip_nl()
            if self._cur().kind == "COMMA":
                self.pos += 1
                continue
            if self._cur().kind == "RBRACK":
                self.pos += 1
                return items
            raise ValueError(f"Line {self._cur().line}: expected ',' or ']'")

    def _parse_dict(self, depth: int) -> dict[str, Any]:
        self._expect("LBRACE")
        out: dict[str, Any] = {}
        while True:
            self._skip_nl()
            if self._cur().kind == "RBRACE":
                self.pos += 1
                return out
            key_tok = self._cur()
            if key_tok.kind not in ("IDENT", "STRING"):
                raise ValueError(f"Line {key_tok.line}: expected dict key")
            self.pos += 1
            anchor = self._skip_decorators()
            self._expect("COLON")
            val = self._parse_value(depth + 1)
            if anchor:
                self.anchors[anchor] = val
            out[key_tok.val] = val
            self._skip_nl()
            if self._cur().kind == "COMMA":
                self.pos += 1

    def _parse_value(self, depth: int) -> Any:
        if depth > MAX_QUIPU_DEPTH:
            raise ValueError(f"QLAW_07_SAFETY_BOUNDS: nesting > {MAX_QUIPU_DEPTH}")
        self._skip_nl()
        anchor = self._skip_decorators()
        tok = self._cur()
        if tok.kind == "AT":
            res: Any = self._parse_table()
        elif tok.kind == "LBRACE":
            res = self._parse_dict(depth)
        elif tok.kind == "LBRACK":
            res = self._parse_list(depth)
        elif tok.kind == "STAR":
            self.pos += 1
            target = self._expect("IDENT").val
            self.alias_expansions += 1
            if self.alias_expansions > MAX_ALIAS_EXPANSIONS:
                raise ValueError("QLAW_04_ACYCLIC_ALIASES: alias budget exceeded (CWE-776)")
            if target not in self.anchors:
                raise ValueError(f"QLAW_04_ACYCLIC_ALIASES: unresolved alias *{target}")
            res = self.anchors[target]
        else:
            res = self._parse_scalar_tok()
        if anchor:
            self.anchors[anchor] = res
        return res


def parse_quipu(wire_text: str) -> Any:
    """Parse and verify a QUIPU/2.1 (or 1.0/2.0) wire string back to Python data."""
    _hdr, body_only, _seal = _split_header_and_seal(wire_text)
    raw_for_scan = re.sub(r"(\:[A-Za-z]+)\?", r"\1_OPT_", body_only)
    tokens = _scan_quipu_tokens(raw_for_scan)
    fixed_tokens = [
        _QTok(
            t.kind,
            t.val[:-5] + "?" if t.kind == "IDENT" and t.val.endswith("_OPT_") else t.val,
            t.line,
        )
        for t in tokens
    ]
    return _QuipuParser(fixed_tokens).parse_document()


def verify_quipu(wire_text: str) -> dict[str, Any]:
    """Verify QUIPU/2.1 SHA-256 knot seal, ^count/^sum invariants, and safety bounds."""
    try:
        hdr, body_only, seal = _split_header_and_seal(wire_text)
        raw_for_scan = re.sub(r"(\:[A-Za-z]+)\?", r"\1_OPT_", body_only)
        tokens = _scan_quipu_tokens(raw_for_scan)
        fixed = [
            _QTok(
                t.kind,
                t.val[:-5] + "?" if t.kind == "IDENT" and t.val.endswith("_OPT_") else t.val,
                t.line,
            )
            for t in tokens
        ]
        parser = _QuipuParser(fixed)
        data = parser.parse_document()
        return {
            "ok": True,
            "valid": True,
            "version": hdr["version"],
            "doc_id": hdr.get("id", ""),
            "mode": hdr.get("mode", "sealed"),
            "knot": seal[0] if seal else "",
            "sha256": seal[1] if seal else "",
            "table_count": parser.table_count,
            "findings": [],
            "data": data,
        }
    except ValueError as exc:
        return {
            "ok": False,
            "valid": False,
            "version": QUIPU_VERSION,
            "findings": [str(exc)],
        }


# ---------------------------------------------------------------------------
# QLOOM/2.0 @weave Kahn-DAG codec (dump_qloom / parse_qloom / plan_weave_waves)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class WeaveTask:
    """Single Bernstein-checked node inside a QLOOM/2.0 @weave plane."""

    node_id: str
    spin: str = "S"
    face: str = "R"
    state: str = "ready"
    deps: tuple[str, ...] = ()
    reads: tuple[str, ...] = ()
    writes: tuple[str, ...] = ()
    lifecycle: str = "pending"


def _weave_nodes_conflict(a: WeaveTask, b: WeaveTask, mode: str) -> bool:
    if mode != "share":
        return False
    active = {"pending", "active"}
    if a.lifecycle not in active or b.lifecycle not in active:
        return False
    r1, w1 = set(a.reads), set(a.writes)
    r2, w2 = set(b.reads), set(b.writes)
    return bool((w1 & w2) or (r1 & w2) or (w1 & r2))


def _validate_weave_nodes(nodes: list[WeaveTask], mode: str) -> dict[str, WeaveTask]:
    pending = {n.node_id: n for n in nodes}
    for n in nodes:
        if n.spin == "Z" and n.writes:
            raise ValueError(f"LAW_05_SPIN_AND_BERNSTEIN: spin=Z node {n.node_id} cannot write")
        if mode == "share" and n.face == "V" and n.writes:
            raise ValueError(
                f"LAW_05_SPIN_AND_BERNSTEIN: face=V shadow node {n.node_id} cannot write"
            )
        missing = [d for d in n.deps if d not in pending]
        if missing:
            raise ValueError(f"LAW_06_DAG_AND_REFS: node {n.node_id} missing deps {missing}")
    return pending


def _select_disjoint_wave(
    ready: deque[str], pending: dict[str, WeaveTask], mode: str
) -> tuple[list[str], list[str]]:
    wave: list[str] = []
    deferred: list[str] = []
    while ready:
        nid = ready.popleft()
        cand = pending[nid]
        if any(_weave_nodes_conflict(cand, pending[w], mode) for w in wave):
            deferred.append(nid)
        else:
            wave.append(nid)
    if not wave:
        raise ValueError("LAW_05_SPIN_AND_BERNSTEIN: unable to schedule Bernstein-disjoint wave")
    return wave, deferred


def plan_weave_waves(nodes: list[WeaveTask], *, mode: str = "share") -> list[list[str]]:
    """Run Kahn's topological sort + Bernstein disjointness check across @weave nodes."""
    pending = _validate_weave_nodes(nodes, mode)
    indeg = {n.node_id: len(n.deps) for n in nodes}
    children: dict[str, list[str]] = {n.node_id: [] for n in nodes}
    for n in nodes:
        for dep in n.deps:
            children[dep].append(n.node_id)

    ready = deque(sorted(nid for nid, deg in indeg.items() if deg == 0))
    waves: list[list[str]] = []
    visited = 0
    while ready:
        wave, deferred = _select_disjoint_wave(ready, pending, mode)
        waves.append(wave)
        visited += len(wave)
        for nid in wave:
            for ch in sorted(children[nid]):
                indeg[ch] -= 1
                if indeg[ch] == 0:
                    deferred.append(ch)
        ready = deque(sorted(deferred))
    if visited != len(nodes):
        raise ValueError("LAW_06_DAG_AND_REFS: cycle detected in @weave dependencies")
    return waves


def _normalize_weave_nodes(raw_nodes: list[dict[str, Any] | WeaveTask]) -> list[WeaveTask]:
    tasks: list[WeaveTask] = []
    for idx, item in enumerate(raw_nodes):
        if isinstance(item, WeaveTask):
            tasks.append(item)
            continue
        nid = str(item.get("node_id") or item.get("id") or f"w_{idx + 1}")
        tasks.append(
            WeaveTask(
                node_id=nid,
                spin=str(item.get("spin", "S")),
                face=str(item.get("face", "R")),
                state=str(item.get("state", "ready")),
                deps=tuple(str(d) for d in (item.get("deps") or ())),
                reads=tuple(str(r) for r in (item.get("reads") or item.get("R") or ())),
                writes=tuple(str(w) for w in (item.get("writes") or item.get("W") or ())),
                lifecycle=str(item.get("lifecycle", "pending")),
            )
        )
    return tasks


def _format_weave_section(tasks: list[WeaveTask], mode: str) -> list[str]:
    if not tasks:
        return []
    lines = ["", f"@weave mode={mode} {{"]
    for n in tasks:
        deps_s = ", ".join(n.deps)
        r_s = ", ".join(json.dumps(r, ensure_ascii=False) for r in n.reads)
        w_s = ", ".join(json.dumps(w, ensure_ascii=False) for w in n.writes)
        lines.append(
            f"  node {n.node_id} spin={n.spin} face={n.face} state={n.state} "
            f"deps=[{deps_s}] R={{{r_s}}} W={{{w_s}}} -> {n.lifecycle}"
        )
    lines.append("}")
    return lines


def _format_contracts_section(clauses: list[dict[str, Any]]) -> list[str]:
    if not clauses:
        return []
    lines = ["", "@contracts {"]
    for idx, cl in enumerate(clauses):
        cid = str(cl.get("clause_id") or f"c{idx + 1}")
        argv = [str(a) for a in (cl.get("witness_argv") or [])]
        if not argv or _SHELL_META_RE.search(argv[0]) or _SHELL_WRAPPER_RE.search(" ".join(argv)):
            raise ValueError(f"LAW_03_SAFE_ARGV: unsafe witness_argv in clause {cid}")
        reqs = ", ".join(f"->{r}" for r in (cl.get("requires") or []))
        argv_s = ", ".join(json.dumps(a, ensure_ascii=False) for a in argv)
        ensures = json.dumps(str(cl.get("ensures", "Verify gate passes")), ensure_ascii=False)
        lines.extend(
            [
                f"  clause {cid} {{",
                f"    requires: [{reqs}]",
                f"    ensures: {ensures}",
                f"    witness_argv: [{argv_s}]",
                "  }",
            ]
        )
    lines.append("}")
    return lines


def _build_qloom_body(
    doc_id: str,
    tier: str,
    state: str,
    parent: str,
    goal: str,
    tasks: list[WeaveTask],
    mode: str,
    clauses: list[dict[str, Any]],
    next_actions: list[str],
    signals: list[str],
) -> str:
    hdr = (
        f"~= {QLOOM_VERSION} id={json.dumps(doc_id)} tier={tier} "
        f"state={state} parent={json.dumps(parent)} epoch=1 admin=working"
    )
    lines = [
        hdr,
        "",
        "@charter {",
        f"  goal: {json.dumps(goal, ensure_ascii=False)}",
        "  lock ceiling: budget tokens<=2000 chars<=8000",
        "}",
    ]
    lines.extend(_format_weave_section(tasks, mode))
    lines.extend(_format_contracts_section(clauses))
    lines.extend(["", "@pulse {", "  focus: _"])
    if signals:
        sig_s = ", ".join(json.dumps(s, ensure_ascii=False) for s in signals)
        lines.append(f"  signals: [{sig_s}]")
    nxt_s = ", ".join(json.dumps(a, ensure_ascii=False) for a in next_actions)
    lines.extend([f"  next: [{nxt_s}]", "  blockers: []", "}"])
    return "\n".join(lines)


def dump_qloom(
    payload: dict[str, Any],
    *,
    doc_id: str = "cortex.weave",
    parent: str = "none",
    max_chars: int = MAX_OUTPUT_CHARS,
) -> str:
    """Serialize workflow/swarm state into Kahn-DAG verified QLOOM/2.0 (<= max_chars)."""
    mode = str(payload.get("weave_mode") or payload.get("mode") or "share")
    if mode not in ("share", "inherit"):
        mode = "share"
    raw_nodes = payload.get("nodes") or payload.get("weave") or []
    tasks = _normalize_weave_nodes(raw_nodes if isinstance(raw_nodes, list) else [])
    if not tasks:
        tasks = [
            WeaveTask(
                node_id="cortex_read",
                spin="Z",
                face="R",
                reads=("refs/wings/*",),
                writes=(),
                lifecycle="pending",
            )
        ]
    plan_weave_waves(tasks, mode=mode)
    goal = str(payload.get("goal") or "Execute verified git-cortex swarm handoff.")
    state = str(payload.get("state") or "ready")
    clauses = list(payload.get("contracts") or [])
    next_actions = [str(x) for x in (payload.get("next") or ["Verify output ceiling."])]
    signals = [str(x) for x in (payload.get("signals") or [])]

    for tier, use_clauses, sigs in (
        ("L2", clauses, signals),
        ("L1", [], signals[:2]),
        ("L0", [], []),
    ):
        body = _build_qloom_body(
            doc_id, tier, state, parent, goal, tasks, mode, use_clauses, next_actions, sigs
        )
        _validate_safe_text(body, label="QLOOM/2.0")
        knot, digest = _sha256_knot(body, "qloom")
        wire = f"{body}\n\n=~ knot={json.dumps(knot)} sha256={json.dumps(digest)} reconciled=true\n"
        if len(wire) <= max_chars:
            return wire

    # Final compact L0 projection preserving header + first wave summary within ceiling.
    compact_goal = goal[:120]
    compact_body = _build_qloom_body(
        doc_id, "L0", state, parent, compact_goal, tasks[:4], mode, [], next_actions[:1], []
    )
    knot, digest = _sha256_knot(compact_body, "qloom")
    wire = (
        f"{compact_body}\n\n=~ knot={json.dumps(knot)} sha256={json.dumps(digest)} "
        "reconciled=true\n"
    )
    if len(wire) > max_chars:
        raise ValueError(f"LAW_07_CLARITY_AND_CEILING: QLOOM wire ({len(wire)}) > {max_chars}")
    return wire


def _parse_weave_node_line(line: str) -> WeaveTask:
    m = re.match(
        r"^node\s+(\S+)\s+spin=([ZS])(?:\s+face=([RV]))?\s+state=(\S+)\s+"
        r"deps=\[([^\]]*)\]\s+R=\{([^}]*)\}\s+W=\{([^}]*)\}\s+->\s+(\S+)$",
        line,
    )
    if not m:
        raise ValueError(f"Malformed QLOOM @weave node: {line!r}")
    deps = tuple(d.strip() for d in m.group(5).split(",") if d.strip())
    reads = tuple(json.loads(f"[{m.group(6)}]") if m.group(6).strip() else [])
    writes = tuple(json.loads(f"[{m.group(7)}]") if m.group(7).strip() else [])
    return WeaveTask(
        node_id=m.group(1),
        spin=m.group(2),
        face=m.group(3) or "R",
        state=m.group(4),
        deps=deps,
        reads=tuple(str(r) for r in reads),
        writes=tuple(str(w) for w in writes),
        lifecycle=m.group(8),
    )


def parse_qloom(wire_text: str) -> dict[str, Any]:
    """Parse and verify a QLOOM/2.0 wire document, returning AST + Kahn wave plan."""
    _validate_safe_text(wire_text, label="QLOOM/2.0")
    lines = [ln for ln in wire_text.splitlines() if ln.strip()]
    if not lines or not lines[0].startswith("~= QLOOM/"):
        raise ValueError("Missing '~= QLOOM/...' header")
    sm = _SEAL_LINE_RE.match(lines[-1].strip())
    if not sm:
        raise ValueError("LAW_01_KNOT_SEAL: missing or malformed QLOOM '=~' seal")
    seal_idx = wire_text.rfind("\n=~ ")
    body = wire_text[:seal_idx].rstrip("\n")
    exp_knot, exp_sha = _sha256_knot(body, "qloom")
    if sm.group(1) != exp_knot or sm.group(2) != exp_sha or sm.group(3) != "true":
        raise ValueError("LAW_01_KNOT_SEAL: QLOOM SHA-256 knot mismatch")

    weave_mode = "share"
    nodes: list[WeaveTask] = []
    goal = ""
    in_weave = False
    for raw in lines[1:-1]:
        s = _strip_comment(raw).strip()
        if not s:
            continue
        wm = _WEAVE_HEAD_RE.match(s)
        if wm:
            in_weave = True
            weave_mode = wm.group(1) or "share"
            continue
        if in_weave and s == "}":
            in_weave = False
            continue
        if in_weave and s.startswith("node "):
            nodes.append(_parse_weave_node_line(s))
        elif s.startswith("goal:"):
            goal = str(json.loads(s.split(":", 1)[1].strip()))

    waves = plan_weave_waves(nodes, mode=weave_mode) if nodes else []
    hdr_attrs = {
        km.group(1): (km.group(3) if km.group(3) is not None else km.group(2))
        for km in re.finditer(r'([A-Za-z_]+)=("([^"]*)"|[^\s]+)', lines[0])
    }
    return {
        "ok": True,
        "version": QLOOM_VERSION,
        "doc_id": hdr_attrs.get("id", ""),
        "tier": hdr_attrs.get("tier", "L2"),
        "state": hdr_attrs.get("state", "ready"),
        "parent": hdr_attrs.get("parent", "none"),
        "goal": goal,
        "weave_mode": weave_mode,
        "nodes": [
            {
                "node_id": n.node_id,
                "spin": n.spin,
                "face": n.face,
                "state": n.state,
                "deps": list(n.deps),
                "reads": list(n.reads),
                "writes": list(n.writes),
                "lifecycle": n.lifecycle,
            }
            for n in nodes
        ],
        "waves": waves,
        "knot": exp_knot,
        "sha256": exp_sha,
        "wire_chars": len(wire_text),
    }


def verify_qloom(wire_text: str, *, max_chars: int = MAX_OUTPUT_CHARS) -> dict[str, Any]:
    """Verify QLOOM/2.0 seal, Kahn-DAG Bernstein disjointness, and 8,000-char ceiling."""
    if len(wire_text) > max_chars:
        return {
            "ok": False,
            "valid": False,
            "findings": [f"LAW_07_CLARITY_AND_CEILING: {len(wire_text)} > {max_chars}"],
        }
    try:
        parsed = parse_qloom(wire_text)
        return {"ok": True, "valid": True, "findings": [], **parsed}
    except ValueError as exc:
        return {"ok": False, "valid": False, "findings": [str(exc)]}


# ---------------------------------------------------------------------------
# SYN-TEX/4.0 English-only SWE L0/L1 symbolic header over verbatim L2 blobs
# ---------------------------------------------------------------------------


def encode_syntex_header(
    payload: dict[str, Any],
    *,
    priority: str = "!0:",
    max_chars: int = MAX_SYNTEX_HEADER_CHARS,
) -> str:
    """Build a compact 100%-English SWE L0/L1 header pointing to lossless L2 blobs."""
    if priority not in ("!0:", "!1:", "!2:", "!3:", "?0:"):
        raise ValueError(f"Invalid SYN-TEX TTL priority {priority!r}")
    text_blob = " ".join(
        str(payload.get(k) or "")
        for k in ("action", "query", "wing", "room", "hall", "summary", "content")
    ).lower()
    codes: list[str] = ["!G0"]
    keyword_rules: tuple[tuple[tuple[str, ...], str], ...] = (
        (("remember", "drawer", "commit"), ";M0"),
        (("search", "walk", "recall", "query"), ";M1"),
        (("diary",), ";M2"),
        (("kg", "triple", "bitemporal"), ";K0"),
        (("as_of", "timeline"), ";K1"),
        (("invalidate",), ";K3"),
        (("tunnel", "ppr", "hop"), ";T1"),
        (("switch", "slot", "focus"), ";F0"),
        (("sleep", "consolidation"), ";S0"),
        (("fts5", "cache", "sqlite"), ";C0"),
        (("vector", "dense", "minilm", "onnx"), ";V0"),
        (("reftable", "cas"), ";R0"),
        (("weave", "dag", "swarm"), ";W0"),
        (("quipu", "seal", "knot"), ";Q0"),
        (("stale", "source_path"), ";X0"),
        (("migrate", "mempalace"), ";P0"),
        (("mine", "jsonl", "transcript"), ";N0"),
        (("wake", "identity"), ";U0"),
    )
    for kws, sym in keyword_rules:
        if any(kw in text_blob for kw in kws) and sym not in codes:
            codes.append(sym)
    blob_sha = str(payload.get("blob_sha") or payload.get("sha") or "")[:12]
    codes.append("MQ0")
    codes.append("UUU")
    pipeline = " > ".join(codes)
    suffix = f" [L2:{blob_sha}]" if blob_sha else ""
    header = f"{priority} {pipeline}{suffix}"
    if len(header) > max_chars:
        header = header[: max(20, max_chars - 3)] + "..."
    return header


def _verify_syntex_expr(expr: str) -> None:
    if _SHELL_WRAPPER_RE.search(expr) or "`" in expr:
        raise ValueError("SLAW_01_BIMODAL_CHARSET: unsafe shell construct in SYN-TEX expression")
    if any(ord(ch) < 32 and ch not in ("\t",) for ch in expr):
        raise ValueError("SLAW_01_BIMODAL_CHARSET: control byte rejected")
    pairs = {"(": ")", "[": "]", "{": "}"}
    closing = set(pairs.values())
    stack: list[str] = []
    for ch in expr:
        if ch in pairs:
            stack.append(pairs[ch])
        elif ch in closing:
            if not stack or stack.pop() != ch:
                raise ValueError("SLAW_02_BALANCED_GROUPS: unbalanced delimiter")
    if stack:
        raise ValueError("SLAW_02_BALANCED_GROUPS: unclosed delimiter")
    stripped = expr.strip()
    if (
        not stripped
        or stripped.endswith((">", "->", "|>", ">>", "*"))
        or stripped.startswith((">", "->", "|>", ">>"))
    ):
        raise ValueError("SLAW_03_VALID_GRAMMAR_OPS: dangling flow operator")


def dump_syntex(
    data: dict[str, Any] | list[dict[str, Any]],
    *,
    doc_id: str = "cortex.syntex",
    max_chars: int = MAX_OUTPUT_CHARS,
) -> str:
    """Serialize English-only SYN-TEX/4.0 L0/L1 symbolic signals + L2 Git blob pointers."""
    records = data if isinstance(data, list) else [data]
    lines = [
        f"~= {SYNTEX_VERSION} id={json.dumps(doc_id, ensure_ascii=False)}",
        '@meta dialect="SYNTEX/4.0"',
        '@meta lexicon="en-swe-core"',
        "",
    ]
    for idx, rec in enumerate(records, start=1):
        sig_expr = encode_syntex_header(rec)
        _verify_syntex_expr(sig_expr)
        sig_line = f"@sig s{idx:02d}: {sig_expr}"
        blob_sha = str(rec.get("blob_sha") or rec.get("sha") or "")
        wing = str(rec.get("wing") or "coding")
        room = str(rec.get("room") or "general")
        drawer_id = str(rec.get("drawer_id") or rec.get("id") or f"item-{idx}")
        ref_line = (
            f"@l2_ref s{idx:02d}: "
            f"wing={json.dumps(wing)} room={json.dumps(room)} "
            f"drawer_id={json.dumps(drawer_id)} blob_sha={json.dumps(blob_sha)}"
        )
        candidate = "\n".join([*lines, sig_line, ref_line]) + "\n"
        if len(candidate) > max_chars:
            break
        lines.extend([sig_line, ref_line])
    wire = "\n".join(lines) + "\n"
    if len(wire) > max_chars:
        raise ValueError(f"SLAW_05_CHAR_CEILING: SYN-TEX wire ({len(wire)}) > {max_chars}")
    return wire


def parse_syntex(wire_text: str) -> dict[str, Any]:
    """Parse and decompile a SYN-TEX/4.0 wire document into English SWE descriptions + L2 refs."""
    _validate_safe_text(wire_text, label="SYN-TEX/4.0")
    lines = [ln.strip() for ln in wire_text.splitlines() if ln.strip()]
    if not lines or not lines[0].startswith("~= SYNTEX/4.0"):
        raise ValueError("Missing '~= SYNTEX/4.0' header")
    meta: dict[str, str] = {}
    signals: list[dict[str, Any]] = []
    l2_refs: list[dict[str, str]] = []
    for raw in lines[1:]:
        if raw.startswith("@meta "):
            km = re.match(r'^@meta\s+([A-Za-z0-9_]+)="([^"]*)"$', raw)
            if km:
                meta[km.group(1)] = km.group(2)
        elif raw.startswith("@sig "):
            sm = re.match(r"^@sig\s+([A-Za-z0-9_.-]+):\s*(.+)$", raw)
            if not sm:
                raise ValueError(f"Malformed @sig line: {raw!r}")
            expr = sm.group(2).strip()
            _verify_syntex_expr(expr)
            base_expr = re.sub(r"\s*\[L2:[^\]]+\]$", "", expr)
            raw_tokens = [
                t.strip()
                for t in re.split(r"\s*(?:>|->|\|>|>>)\s*", re.sub(r"^[!?]\d:\s*", "", base_expr))
                if t.strip()
            ]
            decoded = [ENGLISH_SWE_LEXICON.get(tok, tok) for tok in raw_tokens]
            signals.append(
                {
                    "id": sm.group(1),
                    "expression": expr,
                    "tokens": raw_tokens,
                    "english_expansion": decoded,
                }
            )
        elif raw.startswith("@l2_ref "):
            rm = re.match(r"^@l2_ref\s+([A-Za-z0-9_.-]+):\s*(.+)$", raw)
            if rm:
                attrs = {
                    km.group(1): km.group(2)
                    for km in re.finditer(r'([A-Za-z_]+)="([^"]*)"', rm.group(2))
                }
                attrs["signal_id"] = rm.group(1)
                l2_refs.append(attrs)
    return {
        "ok": True,
        "version": SYNTEX_VERSION,
        "meta": meta,
        "signals": signals,
        "l2_refs": l2_refs,
        "wire_chars": len(wire_text),
    }


def verify_syntex(wire_text: str, *, max_chars: int = MAX_OUTPUT_CHARS) -> dict[str, Any]:
    """Verify SYN-TEX/4.0 static laws SLAW_01..SLAW_05."""
    if len(wire_text) > max_chars:
        return {
            "ok": False,
            "valid": False,
            "findings": [f"SLAW_05_CHAR_CEILING: {len(wire_text)} > {max_chars}"],
        }
    try:
        parsed = parse_syntex(wire_text)
        return {"ok": True, "valid": True, "findings": [], **parsed}
    except ValueError as exc:
        return {"ok": False, "valid": False, "findings": [str(exc)]}


# ---------------------------------------------------------------------------
# Unified format router (`markdown` | `json` | `quipu` | `qloom` | `syntex`)
# ---------------------------------------------------------------------------


def _render_markdown(data: dict[str, Any], max_chars: int) -> str:
    lines: list[str] = []
    for k, v in data.items():
        if isinstance(v, list) and v and all(isinstance(x, dict) for x in v):
            lines.append(f"## {k} ({len(v)})")
            for item in v[:20]:
                summary = ", ".join(f"{ik}={iv}" for ik, iv in list(item.items())[:6])
                lines.append(f"- {summary}")
        elif isinstance(v, dict):
            lines.append(f"- **{k}**: `{json.dumps(v, ensure_ascii=False)}`")
        else:
            lines.append(f"- **{k}**: {v}")
    text = "\n".join(lines)
    if len(text) <= max_chars:
        return text
    suffix = "\n... [TRUNCATED]"
    return text[: max(0, max_chars - len(suffix))] + suffix


def format_triad_output(
    data: dict[str, Any],
    *,
    fmt: str = "json",
    doc_id: str = "cortex.output",
    max_chars: int = MAX_OUTPUT_CHARS,
) -> str:
    """Render *data* in markdown|json|quipu|qloom|syntex bounded to <= *max_chars*."""
    norm = fmt.strip().lower()
    if norm not in SUPPORTED_FORMATS:
        allowed = ", ".join(SUPPORTED_FORMATS)
        raise ValueError(f"Unsupported format {fmt!r}; expected one of: {allowed}")
    if norm == "json":
        from git_cortex.mcp_server import bound_json_payload  # noqa: PLC0415

        return bound_json_payload(data, max_chars=max_chars)
    if norm == "markdown":
        return _render_markdown(data, max_chars=max_chars)
    if norm == "quipu":
        wire = dump_quipu(data, doc_id=doc_id, mode="sealed")
        if len(wire) <= max_chars:
            return wire
        trimmed = {k: (v[:5] if isinstance(v, list) else v) for k, v in data.items()}
        wire = dump_quipu(trimmed, doc_id=doc_id, mode="sealed")
        if len(wire) <= max_chars:
            return wire
        return dump_quipu({"ok": bool(data.get("ok", True)), "truncated": True}, doc_id=doc_id)
    if norm == "qloom":
        return dump_qloom(data, doc_id=doc_id, max_chars=max_chars)
    items = data.get("hits") or data.get("drawers") or [data]
    rec_list = (
        [dict(x) for x in items if isinstance(x, dict)] if isinstance(items, list) else [data]
    )
    return dump_syntex(rec_list or [data], doc_id=doc_id, max_chars=max_chars)
