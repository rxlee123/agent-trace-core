import json

import pytest

from agent_trace_core import load, summary, timeline

S = dict(
    traceId="1" * 32,
    spanId="2" * 16,
    name="x",
    startTimeUnixNano="0",
    endTimeUnixNano="1000000",
)


@pytest.fixture
def read(tmp_path):
    def f(*items):
        p = tmp_path / "input"
        p.write_text("\n".join(json.dumps(x) for x in items))
        return load(p)

    return f


@pytest.mark.parametrize("key", list(S))
def test_required(key, read):
    with pytest.raises(ValueError):
        read({k: v for k, v in S.items() if k != key})


@pytest.mark.parametrize(
    "change",
    [
        dict(traceId="0" * 32),
        dict(traceId="z" * 32),
        dict(spanId="1"),
        dict(spanId=None),
        dict(spanId="0" * 16),
        dict(parentSpanId="2" * 16),
        dict(parentSpanId="3" * 16),
        dict(parentSpanId=False),
        dict(name=" "),
        dict(name=42),
        dict(startTimeUnixNano=-1),
        dict(startTimeUnixNano=1000001),
        dict(endTimeUnixNano=True),
        dict(endTimeUnixNano="1.2"),
        dict(endTimeUnixNano=2**64),
        dict(status={"code": 3}),
        dict(status=None),
        dict(attributes=[{}]),
        dict(attributes=None),
        dict(attributes=[dict(key="x", value={})]),
    ],
)
def test_invalid(change, read):
    with pytest.raises(ValueError):
        read(S | change)


def test_empty(read):
    with pytest.raises(ValueError):
        read()


def test_duplicate(read):
    with pytest.raises(ValueError):
        read(S, S)


def test_cycle(read):
    with pytest.raises(ValueError):
        read(
            S | dict(parentSpanId="3" * 16),
            S | dict(spanId="3" * 16, parentSpanId="2" * 16),
        )


def test_hierarchy(read):
    rows = read(S | dict(parentSpanId="2" * 16, spanId="3" * 16), S)
    assert [r["depth"] for r in rows] == [0, 1]
    assert summary(rows)["wall_ms"] == 1


def test_envelope(read):
    assert read(dict(resourceSpans=[dict(scopeSpans=[dict(spans=[S])])])) == read(S)


def test_multiple(read):
    assert summary(read(S, S | dict(traceId="3" * 32)))["traces"] == 2


@pytest.mark.parametrize("width", [1, 8, 48, 240])
def test_zero(width, read):
    assert next(timeline(read(S | dict(endTimeUnixNano=0)), width)).split("|")[
        1
    ] == "#".ljust(width)


@pytest.mark.parametrize("width", [-1, 0, 241])
def test_width(width, read):
    with pytest.raises(ValueError):
        list(timeline(read(S), width))


def test_error(read):
    rows = read(S | dict(status=dict(code=2)))
    assert "!" in next(timeline(rows))
    assert summary(rows)["errors"] == 1


def test_terminal(read):
    assert "\x1b" not in next(timeline(read(S | dict(name="\x1b[0m"))))
