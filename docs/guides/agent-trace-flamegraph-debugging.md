# Find the slow step in a multi-step agent tool loop

An agent run that takes 4.2 seconds tells you little. The time is spread across planning calls, tool calls, retries and nested HTTP requests. This guide shows how to record each step as a span in a JSONL trace, draw it as a text flame graph with [agent-trace-core](https://github.com/rxlee123/agent-trace-core), and rank steps by self time so the real bottleneck is obvious. The [companion script](https://gist.github.com/rxlee123/19b337175333c36934224767084049de) runs the whole example on Python 3.12 with no model calls.

## Record one span per step

Write one OTLP JSON span per line. Give every step of the loop the same `traceId`, a unique `spanId`, and a `parentSpanId` pointing at the step that called it. Tag the step type with `agent.kind` (for example `llm`, `tool`, `http`) and put token counts and cost only on billable LLM calls so totals are not counted twice.

```json
{"traceId":"abab…ab","spanId":"0000000000000005","parentSpanId":"0000000000000001","name":"tool.fetch_page","startTimeUnixNano":"2040000000","endTimeUnixNano":"3840000000","attributes":[{"key":"agent.kind","value":{"stringValue":"tool"}}]}
```

Mark a failed step with `"status":{"code":2}`. If you already export OpenTelemetry, a `resourceSpans` export per line works as well.

## Draw the loop

```sh
python3.12 -m pip install "git+https://github.com/rxlee123/agent-trace-core@v0.1.0"
python3.12 agent_loop_hotspots.py        # writes demo_trace.jsonl and reports
agent-trace-core timeline demo_trace.jsonl --width 40
```

```text
|########################################|  4200.000 ms 'agent.run'
|######                                  |   600.000 ms   'llm.plan'
|     !!!!!!!!!!!                        |  1000.000 ms   'tool.search'
|               #####                    |   400.000 ms   'llm.replan'
|                   ##################   |  1800.000 ms   'tool.fetch_page'
|                   ####                 |   300.000 ms     'http.get'
|                                    ####|   340.000 ms   'llm.answer'
```

Every row shares one wall-clock scale and indentation shows nesting, so this is a flame graph turned on its side. `!` marks the failed search that forced a second planning call. `agent-trace-core validate` rejects missing parents, cycles and duplicate span IDs first, so the picture is never built on a broken trace.

## Rank by self time, not duration

Total duration overstates parents. `tool.fetch_page` lasts 1800 ms, but 300 ms of that is its own `http.get` child. The companion script subtracts the union of each span's children to get self time:

```text
self time by kind:
  tool    2500.000 ms   59.5%
  llm     1340.000 ms   31.9%
  http     300.000 ms    7.1%
  span      60.000 ms    1.4%

hotspots (self time):
   1500.000 ms   35.7%  tool.fetch_page
   1000.000 ms   23.8%  tool.search  ERROR
    600.000 ms   14.3%  llm.plan
```

In this run the model is not the problem. Tools take 59.5% of wall time. Page parsing inside `tool.fetch_page` takes 1.5 s after the fetch is done, and the failed search costs a full second plus a 400 ms replan. Fix those two before switching to a faster model.

## Gate it in CI

Record a trace from a fixed eval task in CI and fail the build when one step dominates:

```yaml
- run: python agent_loop_hotspots.py traces/run.jsonl --max-self-share 0.3
```

With the demo trace this exits 1 with `FAIL: tool.fetch_page self time 35.7% > 30%`. Pick the share from a few baseline runs on your own tasks. `agent-trace-core summary` also reports total tokens, USD and error count if you want floors on those.

## Limits

agent-trace-core validates complete local traces only. A partial distributed export whose parents live in another service fails validation. The parser holds the file in memory. Traces can contain prompts and user data, so treat them as sensitive and keep them out of public CI logs.

**Disclosure.** We maintain this free MIT project and sell the [$39 Complete Suite Bundle](https://rxlee3.gumroad.com/l/qklfjg), which includes a paid AgentTrace kit. Nothing in this guide requires a purchase. [Browse the free tools](https://rxlee123.github.io/). Written with AI assistance.
