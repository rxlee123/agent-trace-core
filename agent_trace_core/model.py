"""Read complete local spans from OTLP/JSON or individual Span objects."""

import json
import math
import re
from pathlib import Path


def identifier(value, size):
    if (
        not isinstance(value, str)
        or not re.fullmatch(f"[0-9a-fA-F]{{{size}}}", value)
        or not int(value, 16)
    ):
        raise ValueError("invalid span or trace id")
    return value.lower()


def number(value):
    if (
        type(value) not in (str, int)
        or not re.fullmatch("[0-9]{1,20}", str(value))
        or int(value) >= 2**64
    ):
        raise ValueError("expected unsigned integer")
    return int(value)


def normalize(s):
    t = identifier(s["traceId"], 32)
    i = identifier(s["spanId"], 16)
    p = identifier(s["parentSpanId"], 16) if s.get("parentSpanId", "") != "" else None
    a, b = number(s["startTimeUnixNano"]), number(s["endTimeUnixNano"])
    if b < a or not isinstance(s["name"], str) or not s["name"].strip():
        raise ValueError("invalid name or duration")
    attrs = {}
    for kv in s.get("attributes", []):
        key, v = kv["key"], kv["value"]
        if (
            not isinstance(key, str)
            or key in attrs
            or not isinstance(v, dict)
            or len(v) != 1
        ):
            raise ValueError("invalid attribute")
        attrs[key] = next(iter(v.values()))
    inp = number(attrs.get("gen_ai.usage.input_tokens", 0))
    out = number(attrs.get("gen_ai.usage.output_tokens", 0))
    cost = attrs.get("agent.cost_usd", 0)
    if type(cost) not in (int, float) or not math.isfinite(cost) or cost < 0:
        raise ValueError("invalid cost")
    status = s.get("status", {}).get("code", 0)
    if type(status) != int or status not in (0, 1, 2):
        raise ValueError("invalid status")
    kind = attrs.get("agent.kind", "span")
    if not isinstance(kind, str):
        raise ValueError("invalid kind")
    return dict(
        trace=t,
        id=i,
        parent=p,
        name=s["name"],
        kind=kind,
        start=a,
        end=b,
        ms=(b - a) / 1e6,
        tokens=inp + out,
        usd=cost,
        error=status == 2,
        attributes=attrs,
        events=s.get("events", []),
    )


def spans(obj):
    if "resourceSpans" not in obj:
        yield obj
        return
    for resource in obj["resourceSpans"]:
        for scope in resource["scopeSpans"]:
            yield from scope["spans"]


def invalid(_):
    raise ValueError("invalid number")


def load(path):
    index = {}
    with Path(path).open(encoding="utf8") as f:
        for line_no, line in enumerate(f, 1):
            if not line.strip():
                continue
            try:
                for span in spans(json.loads(line, parse_constant=invalid)):
                    row = normalize(span)
                    key = row["trace"], row["id"]
                    if key in index:
                        raise ValueError("duplicate span")
                    index[key] = row
            except (
                ValueError,
                KeyError,
                TypeError,
                IndexError,
                AttributeError,
                OverflowError,
                RecursionError,
            ) as e:
                raise ValueError(f"invalid span or JSON at line {line_no}") from e
    if not index:
        raise ValueError("no spans")
    for row in index.values():
        current = row
        chain = []
        seen = set()
        while "depth" not in current:
            if current["id"] in seen:
                raise ValueError("parent cycle")
            chain.append(current)
            seen.add(current["id"])
            if not current["parent"]:
                break
            current = index.get((row["trace"], current["parent"]))
            if current is None:
                raise ValueError("missing parent")
        for item in reversed(chain):
            item["depth"] = (
                index[row["trace"], item["parent"]]["depth"] + 1
                if item["parent"]
                else 0
            )
    return sorted(index.values(), key=lambda r: (r["start"], r["depth"]))


def summary(rows):
    return dict(
        traces=len({r["trace"] for r in rows}),
        spans=len(rows),
        wall_ms=(max(r["end"] for r in rows) - min(r["start"] for r in rows)) / 1e6,
        errors=sum(r["error"] for r in rows),
        tokens=sum(r["tokens"] for r in rows),
        usd=math.fsum(r["usd"] for r in rows),
    )


def timeline(rows, width=48):
    if not 1 <= width <= 240:
        raise ValueError("width must be 1..240")
    start = min(r["start"] for r in rows)
    duration = max(1, max(r["end"] for r in rows) - start)
    for r in rows:
        left = min(width - 1, (r["start"] - start) * width // duration)
        right = max(left + 1, ((r["end"] - start) * width + duration - 1) // duration)
        bar = " " * left + ("!" if r["error"] else "#") * (right - left)
        yield f"|{bar:<{width}}| {r['ms']:9.3f} ms {'  ' * min(24, r['depth'])}{ascii(r['name'])}"
