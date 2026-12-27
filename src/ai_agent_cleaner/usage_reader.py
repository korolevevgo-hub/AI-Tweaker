"""Read local session accounting, never returning prompts, full paths or identifiers."""

import json
import os
import re
import stat
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from .scanner import _is_link, has_link

MAX_ENTRIES = 24_000
MAX_FILES = 2_000
MAX_BYTES = 256 * 1024 * 1024
MAX_LINE = 2 * 1024 * 1024
MAX_EVENTS = 50_000
MAX_SECONDS = 3.0
_UNKNOWN = "Unknown"
_ROOTS = (("Codex", ".codex/sessions"), ("Claude Code", ".claude/projects"))
_SECRET = re.compile(r"^(?:sk-|gh[pousr]_|github_pat_|xox[baprs]-|AKIA|AIza|eyJ)", re.I)


def _project(cwd, home):
    if not isinstance(cwd, str) or not cwd or len(cwd) > 4096:
        return _UNKNOWN
    path = cwd.replace("\\", "/").rstrip("/")
    parts = path.split("/")
    name = parts[-1]
    if (path == home.as_posix().rstrip("/") or (len(parts) == 3 and parts[1].lower() in ("users", "home"))
            or not name or len(name) > 96 or name in (".", "..") or _SECRET.match(name)
            or not all(c.isalnum() or c in " _-.()@" for c in name)):
        return _UNKNOWN
    return name


def _model(value):
    if (not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.:-]{0,95}", value)
            or _SECRET.match(value)):
        return _UNKNOWN
    return value


def _timestamp(value):
    if not isinstance(value, str) or len(value) > 48:
        raise ValueError
    parsed = datetime.fromisoformat(value[:-1] + "+00:00" if value.endswith("Z") else value)
    if parsed.tzinfo is None:
        raise ValueError
    return parsed.astimezone(timezone.utc)


def _number(data, key):
    value = data.get(key, 0)
    if type(value) is not int or not 0 <= value <= 10**10:
        raise ValueError
    return value


def _counts(data, *, claude=False):
    if not isinstance(data, dict) or not ("input_tokens" in data or "output_tokens" in data):
        raise ValueError
    incoming = _number(data, "input_tokens")
    output = _number(data, "output_tokens")
    if claude:
        cached = _number(data, "cache_read_input_tokens")
        write = _number(data, "cache_creation_input_tokens")
        if "cache_creation_input_tokens" not in data and isinstance(data.get("cache_creation"), dict):
            write = sum(_number(data["cache_creation"], key)
                        for key in ("ephemeral_5m_input_tokens", "ephemeral_1h_input_tokens"))
        return incoming, cached, write, output, 0
    cached = _number(data, "cached_input_tokens")
    write = _number(data, "cache_write_input_tokens")
    reasoning = _number(data, "reasoning_output_tokens")
    if cached + write > incoming or reasoning > output:
        raise ValueError
    # Codex input and output already include cached and reasoning tokens.
    return incoming - cached - write, cached, write, output, reasoning


def _id(value):
    return value if isinstance(value, str) and 0 < len(value) <= 256 else None


class _Rollout:
    def __init__(self, home, path):
        self.home = home
        self.path = path
        self.project = self.model = _UNKNOWN
        self.previous = self.turn = self.session = self.parent = None
        self.partial = False

    def parse(self, row):
        kind = row.get("type")
        if kind not in ("session_meta", "turn_context", "event_msg"):
            return
        payload = row.get("payload")
        if not isinstance(payload, dict):
            raise ValueError
        if kind != "event_msg":
            if kind == "session_meta":
                self.session = _id(payload.get("id"))
                self.parent = _id(payload.get("forked_from_id"))
            else:
                self.turn = _id(payload.get("turn_id"))
            if "cwd" in payload:
                self.project = _project(payload["cwd"], self.home)
            if "model" in payload:
                self.model = _model(payload["model"])
            return
        # Rate-limit-only notifications may have no accounting information.
        if payload.get("type") != "token_count" or payload.get("info") is None:
            return
        info = payload["info"]
        if not isinstance(info, dict):
            raise ValueError
        stamp = _timestamp(row.get("timestamp"))
        total = info.get("total_token_usage")
        last = info.get("last_token_usage")
        current = _counts(total) if total is not None else None
        previous, self.previous = self.previous, current
        if current is not None and previous is not None:
            if current == previous:
                return
            delta = tuple(new - old for new, old in zip(current, previous))
            if min(delta) < 0 or delta[4] > delta[3]:
                # A reset or compacted history cannot yield a reliable delta.
                self.partial = True
                delta = _counts(last) if last is not None else current
        elif last is not None:
            delta = _counts(last)
            if current is not None and current != delta:
                # The first snapshot may include previous turns outside this file.
                self.partial = True
        elif current is not None:
            delta = current
        else:
            raise ValueError
        model = _model(payload.get("model") or info.get("model") or self.model)
        # Forks can replay turns with new outer timestamps. A turn ID and its
        # cumulative counters identify a retained checkpoint across those files.
        if self.turn and current is not None:
            key = (self.turn, current)
        else:
            key = (self.parent or self.session or self.path, stamp, current, delta)
        return key, stamp, model, self.project, delta


def _claude(row, home):
    if row.get("type") != "assistant":
        return
    message = row.get("message")
    if not isinstance(message, dict) or message.get("usage") is None:
        return
    values = _counts(message["usage"], claude=True)
    stamp = _timestamp(row.get("timestamp"))
    model = _model(message.get("model"))
    key = _id(message.get("id")) or _id(row.get("requestId")) or _id(row.get("uuid"))
    return key or (stamp, model, values), stamp, model, _project(row.get("cwd"), home), values


@contextmanager
def _open(path, home, before, directory=False):
    """Pin each directory on POSIX. On Windows check reparse points and file identity."""
    if has_link(path, home) or _is_link(before):
        raise ValueError
    if directory and os.name != "posix":
        yield path
        return
    flags = (os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
             | getattr(os, "O_BINARY", 0))
    fd = None
    try:
        if os.name == "posix":
            fd = os.open(home, flags | os.O_DIRECTORY)
            for part in path.relative_to(home).parts[:-1]:
                parent, fd = fd, os.open(part, flags | os.O_DIRECTORY, dir_fd=fd)
                os.close(parent)
            parent, fd = fd, os.open(path.name, flags | (os.O_DIRECTORY if directory else 0), dir_fd=fd)
            os.close(parent)
        else:
            fd = os.open(path, flags)
        actual = os.fstat(fd)
        if not os.path.samestat(before, actual) or _is_link(actual) or (not directory and actual.st_nlink != 1):
            raise ValueError
        yield fd
    finally:
        if fd is not None:
            os.close(fd)


def _subfolder(agent, depth, name):
    if agent == "Codex":
        return depth < 3 and re.fullmatch(r"[0-9]{4}" if depth == 0 else r"[0-9]{2}", name)
    # Claude stores subagent transcripts under <project>/<session>/subagents/.
    return depth < 2 or (depth == 2 and name == "subagents")


class _Scan:
    def __init__(self, home):
        self.home = home
        self.deadline = time.monotonic() + MAX_SECONDS
        self.incomplete = False
        self.remaining = MAX_BYTES
        self.events = {}

    def files(self):
        candidates = []
        entries_left = MAX_ENTRIES
        pending = [(agent, self.home / name, 0) for agent, name in _ROOTS]
        while pending:
            agent, folder, depth = pending.pop()
            try:
                if has_link(folder, self.home):
                    raise ValueError
                directory = folder.lstat()
                if not stat.S_ISDIR(directory.st_mode):
                    raise ValueError
                with _open(folder, self.home, directory, True) as opened, os.scandir(opened) as entries:
                    for entry in entries:
                        if entries_left <= 0 or time.monotonic() >= self.deadline:
                            self.incomplete = True
                            return candidates
                        entries_left -= 1
                        path = folder / entry.name
                        # Windows DirEntry.stat() can report zero links and inode
                        # even for an ordinary file. Recheck using the path API.
                        info = path.lstat() if os.name == "nt" else entry.stat(follow_symlinks=False)
                        if _is_link(info):
                            self.incomplete = True
                        elif stat.S_ISDIR(info.st_mode):
                            if _subfolder(agent, depth, entry.name):
                                pending.append((agent, path, depth + 1))
                        elif entry.name.endswith(".jsonl") and (agent != "Claude Code" or depth != 2):
                            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                                self.incomplete = True
                            elif info.st_size:
                                candidates.append((info.st_mtime_ns, agent, path, info))
            except FileNotFoundError:
                if depth:
                    self.incomplete = True
            except (OSError, ValueError):
                self.incomplete = True
        return candidates

    def collect(self, agent, parsed):
        if parsed is None:
            return
        key, stamp, model, project, values = parsed
        if not any(values):
            return
        key = (agent, key)
        previous = self.events.get(key)
        incoming, cached, write, output, reasoning = values
        if previous:
            # A streamed Claude response can have distinct partial snapshots
            # for the same message. A final output-only update must not erase
            # earlier input counters, nor should we add repeated counts.
            previous["time"] = min(stamp, previous["time"])
            if agent == "Claude Code":
                for field, value in zip(("input", "cached", "write", "output"), values):
                    previous[field] = max(previous[field], value)
            if previous["model"] == _UNKNOWN:
                previous["model"] = model
            if previous["project"] == _UNKNOWN:
                previous["project"] = project
            return
        self.events[key] = dict(agent=agent, time=stamp, model=model, project=project, input=incoming,
                                cached=cached, write=write, output=output, reasoning=reasoning)

    def consume(self, agent, path, info):
        rollout = _Rollout(self.home, path) if agent == "Codex" else None
        with _open(path, self.home, info) as fd, os.fdopen(fd, "rb", closefd=False) as stream:
            left = info.st_size
            while left:
                if self.remaining <= 0 or len(self.events) >= MAX_EVENTS or time.monotonic() >= self.deadline:
                    self.incomplete = True
                    return
                raw = stream.readline(min(MAX_LINE + 1, self.remaining, left))
                if not raw:
                    self.incomplete = True
                    return
                left -= len(raw)
                self.remaining -= len(raw)
                if len(raw) > MAX_LINE or (left and not raw.endswith(b"\n")):
                    self.incomplete = True
                    while left and not raw.endswith(b"\n"):
                        if self.remaining <= 0 or time.monotonic() >= self.deadline:
                            return
                        raw = stream.readline(min(MAX_LINE, self.remaining, left))
                        if not raw:
                            return
                        left -= len(raw)
                        self.remaining -= len(raw)
                    continue
                if not raw.strip():
                    continue
                try:
                    row = json.loads(raw)
                    if not isinstance(row, dict):
                        raise ValueError
                    self.collect(agent, rollout.parse(row) if rollout else _claude(row, self.home))
                except (ValueError, RecursionError, OverflowError):
                    self.incomplete = True
            if rollout and rollout.partial:
                self.incomplete = True
            after = os.fstat(fd)
            if (after.st_size, after.st_mtime_ns) != (info.st_size, info.st_mtime_ns):
                self.incomplete = True


def read_usage(home, since, until):
    """Return sanitized token events in [since, until) and a partial-results flag."""
    if since.utcoffset() is None or until.utcoffset() is None or since >= until:
        raise ValueError("Expected a time range with timezone information.")
    home = Path(home)
    if not home.is_absolute() or home == Path(home.anchor) or has_link(home, Path(home.anchor)):
        return [], True
    scan = _Scan(home)
    files = sorted(scan.files(), key=lambda entry: (entry[0], entry[2]), reverse=True)
    for index, (_, agent, path, info) in enumerate(files):
        if (index >= MAX_FILES or scan.remaining <= 0 or len(scan.events) >= MAX_EVENTS
                or time.monotonic() >= scan.deadline):
            scan.incomplete = True
            break
        try:
            scan.consume(agent, path, info)
        except (OSError, ValueError):
            scan.incomplete = True
    events = [event for event in scan.events.values() if since <= event["time"] < until]
    return sorted(events, key=lambda event: event["time"]), scan.incomplete
