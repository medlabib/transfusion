"""Django-style query string filter, sort, and pagination parser.

Reference implementation ported to Blood via medlabib/bloodanything.
Returns canonical compact JSON for deterministic caching and safe SQL binding.
"""
from __future__ import annotations

import json

ALLOWED_OPS = frozenset({"eq", "ne", "gt", "gte", "lt", "lte", "contains"})
RESERVED_SQL = frozenset(
    {
        "select",
        "from",
        "where",
        "drop",
        "delete",
        "insert",
        "update",
        "alter",
        "table",
        "union",
        "join",
        "order",
        "group",
        "having",
        "limit",
        "offset",
    }
)
MAX_FILTERS = 12
MAX_SORTS = 4
DEFAULT_LIMIT = 50
MAX_LIMIT = 200
MAX_OFFSET = 1_000_000


def _hex_val(ch: str) -> int:
    code = ord(ch)
    if 48 <= code <= 57:
        return code - 48
    if 65 <= code <= 70:
        return code - 55
    if 97 <= code <= 102:
        return code - 87
    return -1


def _percent_decode(raw: str) -> str:
    out = bytearray()
    i = 0
    n = len(raw)
    while i < n:
        ch = raw[i]
        if ch == "+":
            out.append(32)
            i += 1
        elif ch == "%":
            if i + 2 >= n:
                raise ValueError("invalid percent escape")
            hi = _hex_val(raw[i + 1])
            lo = _hex_val(raw[i + 2])
            if hi < 0 or lo < 0:
                raise ValueError("invalid percent escape")
            val = hi * 16 + lo
            if val == 0:
                raise ValueError("nul byte not allowed")
            out.append(val)
            i += 3
        else:
            code = ord(ch)
            if code == 0:
                raise ValueError("nul byte not allowed")
            out.extend(ch.encode("utf-8"))
            i += 1
    try:
        return out.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError("invalid utf-8 in query") from exc


def _is_valid_ident(name: str) -> bool:
    if len(name) == 0 or len(name) > 64:
        return False
    first = ord(name[0])
    if not (97 <= first <= 122):
        return False
    for ch in name:
        c = ord(ch)
        if not ((97 <= c <= 122) or (48 <= c <= 57) or c == 95):
            return False
    if "__" in name:
        return False
    if name in RESERVED_SQL:
        return False
    return True


def _parse_uint(raw: str) -> int:
    if len(raw) == 0:
        raise ValueError("invalid integer")
    for ch in raw:
        c = ord(ch)
        if not (48 <= c <= 57):
            raise ValueError("invalid integer")
    return int(raw)


def parse_query_spec(query: str) -> str:
    """Parse a Django-style query string into canonical JSON.

    Raises ValueError on malformed syntax, unsafe SQL identifiers, unknown
    lookup operators, invalid numeric bounds, or excessive clauses.
    """
    q = query[1:] if query.startswith("?") else query
    limit = DEFAULT_LIMIT
    offset = 0
    dry_run = False
    filters: list[dict[str, str]] = []
    sorts: list[dict[str, str]] = []

    if len(q) > 0:
        for part in q.split("&"):
            if len(part) == 0:
                continue
            eq = part.find("=")
            if eq < 0:
                raise ValueError("missing equals")
            key = _percent_decode(part[:eq])
            val = _percent_decode(part[eq + 1 :])

            if key == "limit":
                parsed = _parse_uint(val)
                if parsed < 1:
                    raise ValueError("limit must be positive")
                limit = MAX_LIMIT if parsed > MAX_LIMIT else parsed
            elif key == "offset":
                parsed = _parse_uint(val)
                if parsed > MAX_OFFSET:
                    raise ValueError("offset too large")
                offset = parsed
            elif key == "dry_run":
                low = val.lower()
                if low == "1" or low == "true":
                    dry_run = True
                elif low == "0" or low == "false":
                    dry_run = False
                else:
                    raise ValueError("invalid dry_run")
            elif key == "sort":
                if len(val) == 0:
                    continue
                for raw_term in val.split(","):
                    if len(raw_term) == 0:
                        continue
                    if len(sorts) >= MAX_SORTS:
                        raise ValueError("too many sorts")
                    if raw_term.startswith("-"):
                        direction = "desc"
                        field = raw_term[1:]
                    else:
                        direction = "asc"
                        field = raw_term
                    if not _is_valid_ident(field):
                        raise ValueError("invalid sort field")
                    sorts.append({"dir": direction, "field": field})
            else:
                if len(filters) >= MAX_FILTERS:
                    raise ValueError("too many filters")
                sep = key.find("__")
                if sep >= 0:
                    field = key[:sep]
                    op = key[sep + 2 :]
                else:
                    field = key
                    op = "eq"
                if not _is_valid_ident(field):
                    raise ValueError("invalid filter field")
                if op not in ALLOWED_OPS:
                    raise ValueError("unknown operator")
                filters.append({"field": field, "op": op, "value": val})

    filters.sort(key=lambda item: (item["field"], item["op"], item["value"]))
    out = {
        "dry_run": dry_run,
        "filters": filters,
        "limit": limit,
        "offset": offset,
        "sorts": sorts,
    }
    return json.dumps(out, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
