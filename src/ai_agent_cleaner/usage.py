"""Local token accounting. No raw session data leaves the reader."""

import re
from datetime import datetime, time, timedelta, timezone
from decimal import Decimal

from . import private_store
from .usage_reader import read_usage

_FIELDS = ("input", "cached", "write", "output")
_CAP = 128
_FILE = "rates.json"
# Standard short-context text API reference prices, USD per million tokens.
# Order matches _FIELDS. Rates and assumptions are documented in docs/usage.md.
_STANDARD = {
    "Codex": {
        "gpt-5-codex": (1.25, 0.125, None, 10),
        "gpt-5.2-codex": (1.75, 0.175, None, 14),
        "gpt-5.3-codex": (1.75, 0.175, None, 14),
        "gpt-5.4": (2.5, 0.25, None, 15),
        "gpt-5.4-mini": (0.75, 0.075, None, 4.5),
        "gpt-5.5": (5, 0.50, None, 30),
        "gpt-6-luna": (0.10, 0.01, 0.125, 0.5),
        "gpt-6.1-terra": (1, 0.05, 1.25, 5),
        "gpt-6.2-sol": (2, 0.10, 2.5, 10),
        "gpt-6.3-astra": (8, 0.40, 10, 40),
    },
    "Claude Code": {
        **dict.fromkeys(("claude-opus-4-5", "claude-opus-4-6", "claude-opus-4-7", "claude-opus-4-8",
                         "claude-opus-4-5-20251101"), (5, 0.5, 6.25, 25)),
        **dict.fromkeys(("claude-sonnet-4-5", "claude-sonnet-4-6", "claude-sonnet-4-5-20250929"),
                        (3, 0.3, 3.75, 15)),
        **dict.fromkeys(("claude-haiku-4-5", "claude-haiku-4-5-20251001"), (1, 0.1, 1.25, 5)),
    },
}


def _validate(row):
    if not isinstance(row, dict) or set(row) != {"agent", "model", *_FIELDS}:
        raise ValueError("Invalid rate.")
    agent, model = row["agent"], row["model"]
    if (not isinstance(agent, str) or agent not in _STANDARD or not isinstance(model, str)
            or model in ("Other", "Unknown") or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.:+-]{0,127}", model)):
        raise ValueError("Invalid model.")
    for field in _FIELDS:
        price = row[field]
        if price is None:
            continue
        if type(price) not in (float, int) or not 0 <= price <= 1_000_000 or Decimal(str(price)).as_tuple().exponent < -6:
            raise ValueError("Invalid rate.")
    return agent, model


def _load(home):
    try:
        raw = private_store.load(home, _FILE)
        if raw is None:
            return {}, None
        if not isinstance(raw, list) or len(raw) > _CAP:
            raise ValueError
        rates = {_validate(row): row for row in raw}
        if len(rates) != len(raw):
            raise ValueError
        return rates, raw
    except (OSError, ValueError, RecursionError):
        raise ValueError("Could not read local rates.") from None


def save_rate(home, row, available):
    key = _validate(row)
    rates, raw = _load(home)
    if key not in available and key not in rates:
        raise ValueError("Choose a model from the current report.")
    if all(row[k] is None for k in _FIELDS):
        rates.pop(key, None)
    else:
        rates[key] = row
    if len(rates) > _CAP:
        raise ValueError("Too many rates.")
    try:
        private_store.save(home, _FILE, list(rates.values()), raw)
    except (ValueError, OSError, RecursionError):
        raise ValueError("Could not save your rates. Check local storage and try again.") from None
    return {"saved": True}


def _rate(key, overrides):
    if key in overrides:
        return dict(overrides[key], source="custom")
    agent, model = key
    standard = _STANDARD[agent].get(model)
    return dict(zip(_FIELDS, standard or (None,) * 4), agent=agent, model=model,
                source="standard" if standard else "unknown")


def _blank(**labels):
    return dict(input=0, cached=0, write=0, output=0, reasoning=0, total=0, cost=0, unpriced=0, last=None, **labels)


def _add(row, event, cost, unpriced):
    for field in _FIELDS:
        row[field] += event[field]
        row["total"] += event[field]
    row["reasoning"] += event["reasoning"]
    row["cost"] += cost
    row["unpriced"] += unpriced
    if row["last"] is None or row["last"] < event["time"]:
        row["last"] = event["time"]


def _finish(row):
    if row["last"]:
        row["last"] = row["last"].astimezone(timezone.utc).isoformat()
    # Integer token counts × millionths of a dollar / million tokens.
    row["cost"] /= 10**12
    return row


def _rank(rows):
    return [_finish(row) for row in sorted(rows.values(), key=lambda row: (-row["total"], row["name"]))]


def report(home, days, now=None):
    if type(days) is not int or days not in (1, 7, 30):
        raise ValueError("Unsupported reporting period.")
    now = now or datetime.now(timezone.utc)
    first = now.astimezone().date() - timedelta(days=days - 1)
    # Naive local midnight is converted using the offset on that date (including DST).
    start = datetime.combine(first, time.min).astimezone(timezone.utc)
    until = now + timedelta(microseconds=1)
    events, incomplete = read_usage(home, start, until)
    overrides, _ = _load(home)
    totals, agents, models, projects, daily = _blank(), {}, {}, {}, {}
    for offset in range(days):
        name = (first + timedelta(days=offset)).isoformat()
        daily[name] = _blank(name=name)
    rates = {key: _rate(key, overrides) for key in overrides}
    for event in events:
        if not start <= event["time"] < until:
            continue
        day = event["time"].astimezone().date().isoformat()
        agent, model, project = event["agent"], event["model"], event["project"]
        key = (agent, model)
        if key not in models and len(models) >= _CAP:
            key = (agent, "Unknown")
            incomplete = True
        if project not in projects and len(projects) >= _CAP:
            project = "Other"
        if key not in rates:
            rates[key] = _rate(key, overrides)
        cost = unpriced = 0
        for field in _FIELDS:
            price = rates[key][field]
            if price is None:
                unpriced += event[field]
            else:
                cost += event[field] * round(price * 1_000_000)
        for group in (totals, daily[day], agents.setdefault(agent, _blank(name=agent)),
                      models.setdefault(key, _blank(agent=agent, name=key[1])),
                      projects.setdefault(project, _blank(name=project))):
            _add(group, event, cost, unpriced)
    return dict(days=days, incomplete=incomplete, totals=_finish(totals), daily=[_finish(r) for r in daily.values()],
                agents=_rank(agents), models=_rank(models), projects=_rank(projects),
                rates=[rates[key] for key in sorted(rates) if key[1] != "Unknown"])
