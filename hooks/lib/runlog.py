"""Read a transcript, add up the tokens and price them."""
import json
from datetime import datetime
from pathlib import Path

PRICES = json.loads((Path(__file__).parent.parent.parent / "scripts" / "prices.json").read_text(encoding="utf-8"))


def price(model, u):
    """USD at list price for one message, or None for an unknown model."""
    p = next((v for k, v in PRICES["models"].items() if model.startswith(k)), None)
    if p is None:
        return None
    cc = u.get("cache_creation") or {}
    w1h = cc.get("ephemeral_1h_input_tokens", 0)
    w5m = (u.get("cache_creation_input_tokens") or 0) - w1h
    read, inp = u.get("cache_read_input_tokens") or 0, u.get("input_tokens") or 0
    if "above" in p and inp + read + w1h + w5m > p["above"]["tokens"]:
        p = p["above"]
    total = (inp * p["input"] + w5m * p["write_5m"] + w1h * p["write_1h"]
             + read * p["read"] + (u.get("output_tokens") or 0) * p["output"])
    return total / 1e6 * (PRICES["fast_multiplier"] if u.get("speed") == "fast" else 1)


def messages(path):
    """One entry per API message. A streamed message appears on several lines; the last wins."""
    seen = {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            try:
                d = json.loads(line)
            except ValueError:
                continue
            m = d.get("message") or {}
            if d.get("type") == "assistant" and m.get("usage") and m.get("model") != "<synthetic>":
                seen[m.get("id") or d.get("uuid")] = (d.get("timestamp") or "", m.get("model") or "", m["usage"])
    # the advisor tool runs on its own model inside the message, and the message's own totals leave it out
    return list(seen.values()) + [(ts, i.get("model") or "advisor", i) for ts, _, u in seen.values()
                                  for i in u.get("iterations") or [] if i.get("type") == "advisor_message"]


def _time(ts):
    return datetime.fromisoformat(ts.replace("Z", "+00:00")) if ts else None


def summarize(msgs):
    """Group by model."""
    out = {}
    for _, model, u in msgs:
        r = out.setdefault(model, {"calls": 0, "input": 0, "cache_write": 0, "cache_read": 0, "output": 0, "usd": 0.0})
        r["calls"] += 1
        r["input"] += u.get("input_tokens") or 0
        r["cache_write"] += u.get("cache_creation_input_tokens") or 0
        r["cache_read"] += u.get("cache_read_input_tokens") or 0
        r["output"] += u.get("output_tokens") or 0
        c = price(model, u)
        r["usd"] = None if c is None or r["usd"] is None else r["usd"] + c
    return out


def stages(state):
    f = state / "stages.jsonl"
    return [json.loads(l) for l in f.read_text(encoding="utf-8").splitlines() if l] if f.is_file() else []


def stage_at(marks, session, ts):
    """Stage marked last before this moment, in this session."""
    cur = {"task": "", "stage": "unmarked"}
    for m in marks:
        if m["session"] == session and m["ts"] <= ts:
            cur = m
    return cur["task"], cur["stage"]


def _write(state, kind, key, rows):
    d = state / "runs"
    d.mkdir(exist_ok=True)
    (d / ("%s-%s.json" % (kind, key))).write_text(json.dumps(rows, indent=1), encoding="utf-8")


def _row(session, agent, task, stage, msgs):
    ts = [m[0] for m in msgs if m[0]]
    secs = (_time(max(ts)) - _time(min(ts))).total_seconds() if ts else 0
    return {"session": session, "agent": agent, "task": task, "stage": stage, "start": min(ts, default=""),
            "seconds": round(secs), "models": summarize(msgs)}


def record_agent(data, state):
    path = data.get("agent_transcript_path")
    if not path or not Path(path).expanduser().is_file():
        return
    msgs = messages(Path(path).expanduser())
    if msgs:
        task, stage = stage_at(stages(state), data["session_id"], min(m[0] for m in msgs))
        name = (data.get("agent_type") or "agent").rsplit(":", 1)[-1]
        _write(state, "agent", data["agent_id"], [_row(data["session_id"], name, task, stage, msgs)])


def record_session(data, state):
    """Rewritten at every stop, so the file always holds the whole session."""
    path = Path(data.get("transcript_path") or "").expanduser()
    if not path.is_file():
        return
    marks, groups = stages(state), {}
    for m in messages(path):
        groups.setdefault(stage_at(marks, data["session_id"], m[0]), []).append(m)
    if groups:
        _write(state, "session", data["session_id"],
               [_row(data["session_id"], "main", t, s, ms) for (t, s), ms in groups.items()])
