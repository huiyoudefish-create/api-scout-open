"""Bounded JSON decoding shared by the HAR envelope and embedded JSON text."""
import json
import math

MAX_BYTES = 5 * 1024 * 1024
MAX_ENTRIES = 1000
MAX_DEPTH = 32
MAX_TOKENS = 180_000
MAX_BODY = 128 * 1024
MAX_FIELDS = 256
MAX_SHAPE_NODES = 40_000


class Rejected(Exception):
    """Only fixed internal codes may leave the parser."""


def _guard(text):
    # Count structure before json.loads allocates a potentially huge object tree.
    depth = tokens = 0
    quoted = escaped = False
    for ch in text:
        if quoted:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                quoted = False
        elif ch == '"':
            quoted = True
        elif ch in "[{":
            depth += 1
            tokens += 1
            if depth > MAX_DEPTH:
                raise Rejected("depth_limit")
        elif ch in "]}":
            depth -= 1
            if depth < 0:
                raise Rejected("bad_json")
        elif ch in ":,":
            tokens += 1
        if tokens > MAX_TOKENS:
            raise Rejected("structure_limit")


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise Rejected("duplicate_key")
        result[key] = value
    return result


def _number(text):
    if len(text) > 128:
        raise Rejected("bad_number")
    if not any(c in text for c in ".Ee"):
        return int(text)
    value = float(text)
    if not math.isfinite(value):
        raise Rejected("bad_number")
    return value


def _invalid(_text):
    raise Rejected("bad_number")


def decode(text):
    _guard(text)
    try:
        return json.loads(text, object_pairs_hook=_unique, parse_constant=_invalid,
                          parse_float=_number, parse_int=_number)
    except (ValueError, RecursionError, OverflowError):
        raise Rejected("bad_json") from None
