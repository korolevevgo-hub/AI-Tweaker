"""Private, read-only overview of personal agent data. All formats share one scan."""

import json
import locale
import os
import textwrap
from collections import Counter
from html import escape

from . import scanner, security_audit
from .workspace import CONFIG_OWNERS


def default_language():
    setting = (os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES")
               or os.environ.get("LANG") or locale.getlocale()[0] or "")
    prefix = setting.lower().split(".")[0].replace("-", "_").split("_")[0]
    return "ru" if prefix in ("ru", "russian") else "en"


def storage_totals(rows, candidates):
    """Use the same logical byte accounting as the single-agent MCP tool."""
    total = sum(row.size for row in rows)
    eligible = sum(row.size for row in candidates)
    return dict(logical_bytes=total, eligible_bytes=eligible, protected_bytes=total - eligible)


def _storage(profiles, home, locations):
    keys = locations["detected"]
    # One shared target set excludes nested roots and aliases across all profiles.
    rows = scanner.scan([profiles[key] for key in keys], home, (), False)
    agents = []
    for key in keys:
        items = [row for row in rows if row.agent_id == key]
        candidates = [row for row in items if row.cleanable and row.size_complete]
        partial = key in locations["skipped_agents"] or any(not row.size_complete for row in items)
        agents.append(dict(
            name=profiles[key].name, **storage_totals(items, candidates),
            cache_bytes=sum(row.size for row in candidates if row.category == "cache"),
            log_bytes=sum(row.size for row in candidates if row.category == "logs"),
            incomplete=partial,
        ))
    agents.sort(key=lambda row: -row["logical_bytes"])
    return agents, locations["incomplete"] or any(row["incomplete"] for row in agents)


# Only show fixed guidance. Never include a path, server name, token, or parser error.
_MCP_ADVICE = {
    "credentials": ("Move secrets out of MCP URLs.", "Уберите секреты из адресов MCP."),
    "writable": ("Restrict who can edit MCP settings.", "Ограничьте доступ к записи настроек MCP."),
    "approval": ("Approve project servers individually.", "Подтверждайте серверы проекта по одному."),
    "trusted": ("Review servers that skip confirmation.", "Проверьте серверы, работающие без подтверждения."),
    "http": ("Use HTTPS for remote connections.", "Используйте HTTPS для удалённых подключений."),
    "conflict": ("Compare destinations under the same name.", "Сверьте адреса и команды у одноимённых серверов."),
    "duplicate": ("Check whether repeated targets are intentional.", "Проверьте, нужны ли повторы одной команды или адреса."),
}

_PERMISSION_ADVICE = {
    "full_access": ("Limit full access to the workspace.", "Ограничьте полный доступ папкой проекта."),
    "network": ("Check whether shell commands need network access.", "Проверьте, нужен ли командам доступ к сети."),
    "profile": ("Review the active permissions profile.", "Проверьте активный профиль разрешений."),
    "proceed": ("Review automatic tool approval.", "Проверьте автоматическое подтверждение действий."),
    "workspace": ("Review access outside the workspace.", "Проверьте доступ за пределами проекта."),
    "command": ("Narrow wildcard command permissions.", "Ограничьте разрешения для команд терминала."),
    "mcp": ("Review wildcard MCP permissions.", "Проверьте разрешение на вызов любых инструментов MCP."),
    "wildcard": ("Review broad allow rules.", "Проверьте слишком широкие разрешения."),
    "bypass": ("Restore permission prompts.", "Верните запросы подтверждения."),
    "auto_mcp": _MCP_ADVICE["approval"],
    "http": _MCP_ADVICE["http"],
    "writable": ("Restrict who can edit settings.", "Ограничьте доступ к записи настроек."),
    "bash": ("Narrow the Bash allow list.", "Сократите список разрешённых команд Bash."),
    "powershell": ("Narrow the PowerShell allow list.", "Сократите список разрешённых команд PowerShell."),
}

_MCP_OWNERS = {**CONFIG_OWNERS, ".qwen/settings.json": "Qwen Code", ".gigacode/settings.json": "GigaCode"}


def _mcp(result, ru):
    codes = Counter(row["code"] for row in result["findings"])
    counts = result["counts"]
    # Doctor caps its details, but always reports exact totals by level.
    complete_split = codes["duplicate"] + codes["conflict"] == counts["info"]
    actions = []
    for code, advice in _MCP_ADVICE.items():
        if not codes[code]:
            continue
        owners = {_MCP_OWNERS[pos["source"]] for row in result["findings"] if row["code"] == code
                  for pos in (row, row["other"]) if pos and pos["source"] in _MCP_OWNERS}
        prefix = ", ".join(sorted(owners)) + " · " if owners else ""
        actions.append(prefix + advice[ru])
    if result["omitted"]:
        actions.append(("Some details are omitted. Review all MCP settings.",
                        "Показаны не все детали. Проверьте настройки MCP целиком.")[ru])
    if result["incomplete"]:
        actions.append(("Check file access and MCP syntax, then rerun.",
                        "Проверьте доступ и синтаксис настроек MCP, затем повторите проверку.")[ru])
    return dict(entries=result["entries"], comparisons=counts["info"],
                duplicates=codes["duplicate"] if complete_split else None,
                conflicts=codes["conflict"] if complete_split else None,
                high=counts["high"], warnings=counts["warning"], omitted=result["omitted"],
                incomplete=result["incomplete"], actions=actions)


def _permissions(result, ru):
    counts = Counter(row["severity"] for row in result["findings"])
    actions = []
    for item in result["findings"]:
        agent, _, code = item["id"].partition("_")
        name = {"codex": "Codex", "claude": "Claude Code", "antigravity": "Antigravity CLI",
                "agymcp": "Antigravity MCP"}.get(agent)
        if name and code in _PERMISSION_ADVICE:
            actions.append(f"{name} · {_PERMISSION_ADVICE[code][ru]}")
    if result["incomplete"]:
        actions.append(("Check access and syntax in the agent settings.",
                        "Проверьте доступ и синтаксис настроек агентов.")[ru])
    return dict(checked=result["checked"], missing=result["missing"], high=counts["high"],
                warnings=counts["warning"], info=counts["info"], incomplete=result["incomplete"],
                actions=actions)


def collect(profiles, home, list_agents, diagnose_mcp, audit_permissions, language):
    """Keep independent checks useful when an input location is inaccessible."""
    ru = language == "ru"
    try:
        agents, partial = _storage(profiles, home(), list_agents())
    except (OSError, ValueError, RuntimeError):
        agents, partial = [], True
    failed = dict(incomplete=True, actions=[("Check access and rerun the report.",
                                           "Проверьте доступ и повторите проверку.")[ru]])
    try:
        mcp = _mcp(diagnose_mcp(), ru)
    except (OSError, ValueError, RuntimeError):
        mcp = dict(entries=None, **failed)
    try:
        permissions = _permissions(audit_permissions(), ru)
    except (OSError, ValueError, RuntimeError):
        permissions = dict(checked=None, **failed)
    sizes = {key: sum(row[key] for row in agents)
             for key in ("logical_bytes", "eligible_bytes", "protected_bytes", "cache_bytes", "log_bytes")}
    return dict(read_only=True, incomplete=partial or mcp["incomplete"] or permissions["incomplete"],
                storage_incomplete=partial, **sizes, agents=agents, mcp=mcp, permissions=permissions)


def _size(value):
    for unit in ("B", "KiB", "MiB", "GiB", "TiB", "PiB"):
        if value < 1024 or unit == "PiB":
            return f"{value:g} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024


def _labels(report, ru):
    def size(key):
        return _size(report[key])

    return dict(
        title=("Local agent report", "Локальный отчёт об агентах")[ru],
        status=("Read only", "Только чтение")[ru],
        total=("Measured", "Измерено")[ru],
        review=("To review", "К проверке")[ru],
        kept=("Outside cleanup", "Вне очистки")[ru],
        categories=(("Cache {}  ·  Logs {}", "Кэш {}  ·  Журналы {}")[ru]
                    .format(size("cache_bytes"), size("log_bytes"))),
        agents=("Agent data", "Данные агентов")[ru],
        storage_note=(
            ("Some locations were skipped. Measured sizes may be incomplete.",
             "Часть путей пропущена. Измеренные размеры могут быть неполными.")[ru]
            if report["storage_incomplete"] else ""),
        empty=(("No agent data could be measured.", "Не удалось измерить данные агентов.")[ru]
               if report["storage_incomplete"] else
               ("No known personal agent data found.", "В личных папках нет известных данных агентов.")[ru]),
        next_step=(("Preview caches and logs in AI Tweaker before cleanup.",
                    "Перед очисткой откройте предпросмотр кэша и журналов в AI Tweaker.")[ru]
                   if report["eligible_bytes"] else ""),
        footer=("Personal data only. Logical sizes. No files changed or MCP servers started.",
                "Личные папки. Логические размеры. Без изменений и запуска серверов MCP.")[ru],
    )


def _checks(report, ru):
    for key, title, metric in (("mcp", "MCP", "entries"),
                               ("permissions", ("Permissions", "Разрешения")[ru], "checked")):
        data = report[key]
        summary = []
        if data[metric] is None:
            summary.append(("Unavailable", "Недоступно")[ru])
        elif key == "mcp":
            if data["entries"]:
                summary.append(("Entries {}", "Записей {}")[ru].format(data["entries"]))
                if data["duplicates"] is None:
                    summary.append(("Duplicates and conflicts {}", "Повторов и конфликтов {}")[ru]
                                   .format(data["comparisons"]))
                else:
                    summary.extend([("Duplicates {}", "Повторов {}")[ru].format(data["duplicates"]),
                                    ("Conflicts {}", "Конфликтов {}")[ru].format(data["conflicts"])])
            else:
                summary.append(("No entries found", "Записей не найдено")[ru])
        elif data["missing"] == len(security_audit.PERSONAL_SOURCES):
            summary.append(("No supported settings found", "Поддерживаемые настройки не найдены")[ru])
        else:
            summary.append(("Checked {} of {} files", "Проверено {} из {}")[ru].format(
                data["checked"], len(security_audit.PERSONAL_SOURCES)))
            if data["missing"]:
                summary.append(("Missing {}", "Отсутствует {}")[ru].format(data["missing"]))
        if data.get("high"):
            summary.append(("High risk {}", "Высокий риск {}")[ru].format(data["high"]))
        if data.get("warnings"):
            summary.append(("Warnings {}", "Предупреждений {}")[ru].format(data["warnings"]))
        if data["incomplete"]:
            summary.append(("Partial check", "Неполная проверка")[ru])
        yield title, "  ·  ".join(summary), data["actions"]


def _text(report, labels, ru):
    out = [f'AI Tweaker   /   {labels["title"]}   ·   {labels["status"]}', "─" * 70]
    out.append("   ".join(f'{labels[label]}  {_size(report[key])}' for label, key in
                          (("total", "logical_bytes"), ("review", "eligible_bytes"), ("kept", "protected_bytes"))))
    out.append(labels["categories"])
    if labels["storage_note"]:
        out.append("! " + labels["storage_note"])
    agents = report["agents"]
    if agents:
        max_size = agents[0]["logical_bytes"] or 1
        width = max(len(row["name"]) for row in agents)
        out.extend(["", f'{labels["agents"]} ({len(agents)})'.ljust(width + 20)
                    + f'{labels["total"]:>11} {labels["review"]:>12}'])
        for row in agents:
            total = row["logical_bytes"]
            filled = max(bool(total), round(total / max_size * 16))
            bar = "█" * filled + "·" * (16 - filled)
            out.append(f'{row["name"]:<{width}}  {bar}  {_size(total):>11} {_size(row["eligible_bytes"]):>12}'
                       + (" !" if row["incomplete"] else ""))
    else:
        out.extend(["", labels["empty"]])
    if labels["next_step"]:
        out.append("→ " + labels["next_step"])
    for title, summary, actions in _checks(report, ru):
        out.extend(["", textwrap.fill(f"{title}   {summary}", width=76, subsequent_indent="  ")])
        out.extend(textwrap.fill("  → " + advice, width=76, subsequent_indent="    ") for advice in actions)
    out.extend(["", textwrap.fill(labels["footer"], width=76)])
    return "\n".join(out)


_STYLE = """
:root{color-scheme:dark;--paper:#142225;--muted:#a9bcbd;--line:#2c3c40;--accent:#bcf599;--blue:#8ebfc7}
*{box-sizing:border-box}
body{margin:0;background:#0b1417;color:#f4f9f8;font:15px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}
main{width:min(932px,92%);margin:38px auto;font-variant-numeric:tabular-nums}
header,.head,.figures,.key{display:flex;align-items:center;gap:12px}
header{margin-bottom:26px;font-size:19px;letter-spacing:-.03em}
header i{display:flex;align-items:center;justify-content:center;height:34px;width:34px;border-radius:10px;
 background:var(--accent);gap:3px}
header i:before,header i:after{content:"";width:4px;height:15px;border-radius:4px;
 background:#10251c;transform:skew(-16deg) translateY(3px)}
header i:after{transform:skew(-16deg) translateY(-3px)}
header span{font-size:13px;margin-left:auto;letter-spacing:0;border:1px solid var(--line);border-radius:100px;
 padding:5px 13px;color:var(--accent)}
h1,h2,p{margin:0}
h1{font-size:clamp(23px,4vw,36px);line-height:1.13;letter-spacing:-.04em;margin-bottom:22px}
h2{font-size:19px;letter-spacing:-.02em}
section{padding:24px 28px;background:var(--paper);border:1px solid var(--line);border-radius:18px;margin-bottom:16px}
.figures{justify-content:space-between;align-items:end;flex-wrap:wrap;margin-bottom:20px;gap:18px}
strong{font-size:clamp(22px,3vw,34px);line-height:1.3;letter-spacing:-.045em}
.figures>div:first-child strong{font-size:clamp(36px,6vw,60px);line-height:1.1}
.key,footer,p{color:var(--muted);font-size:14px}
.key{gap:7px;margin-bottom:6px}
.key:before{content:"";background:var(--blue);border-radius:3px;width:10px;height:10px}
.figures>div:first-child .key:before{display:none}
.review .key:before,.meter i{background:var(--accent)}
.review{color:var(--accent)}
.meter{height:9px;border-radius:10px;overflow:hidden;background:var(--line)}
.meter span,.meter i{display:block;height:100%}
.meter span{background-color:var(--blue)}
.hero .meter{height:14px;margin-bottom:14px}
.hero p{display:inline-block;margin-right:12px}
.hero .note,.flag{color:#ffd196}
.head{justify-content:space-between;margin-bottom:16px}
.head span{color:var(--muted);font-size:15px;font-weight:400;margin-left:6px}
.row{display:grid;grid-template-columns: minmax(0,1.1fr) minmax(0,1fr) 100px 100px;
 align-items:center;text-align:right;gap:18px;padding:12px 0;border-top:1px solid var(--line)}
.row>b{text-align:left;font-weight:500}
.row>span{white-space:nowrap}
.row.labels{font-size:13px;color:var(--muted);border:0;padding:0 0 8px}
.next{color:var(--accent);margin-top:12px}
.checks{display:grid;grid-template-columns:1fr 1fr;gap:16px}
.checks p{margin-top:8px}
ul{padding:0;margin:15px 0 0;list-style:none}
li{padding:9px 0 0 21px;position:relative}
li:before{content:"→";color:#ffd196;position:absolute;left:0}
footer{padding:4px 0;text-align:center}
@media(max-width:700px){
 main{margin:20px auto}
 section{padding:18px}
 .checks{display:block}
 .figures>div:first-child{width:100%}
 .figures{justify-content:flex-start;column-gap:28px}
 .row{grid-template-columns:minmax(0,1fr) auto;gap:3px 12px;font-size:14px}
 .row .meter{grid-row:2}
 .row .review{grid-column:2;grid-row:2;font-size:12px}
 .row.labels{display:none}
 .row .review:before{content:attr(data-caption) " "}
}
@media print{
 :root{color-scheme:light;--paper:white;--line:#dedede;--muted:#47515b;--blue:#97bfc3;--accent:#78bd68}
 body{background:white;color:black}
 main{width:100%;margin:0}
 section{break-inside:avoid}
 .meter,header i,.key:before{print-color-adjust:exact;-webkit-print-color-adjust:exact}
 .review,header span,.next,.hero .note,.flag,li:before{color:#235a54}
}
"""


def _meter(total, eligible, scale):
    width = 100 * total / (scale or 1)
    portion = 100 * eligible / (total or 1)
    return (f'<div class="meter" aria-hidden="true"><span style="width:{width:.3f}%">'
            f'<i style="width:{portion:.3f}%"></i></span></div>')


def _html(report, labels, ru):
    title = labels["title"]
    parts = [
        f'<!doctype html><html lang="{"ru" if ru else "en"}"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'">',
        f'<title>AI Tweaker · {title}</title><style>{_STYLE}</style></head><body><main>',
        f'<header><i aria-hidden="true"></i><b>AI Tweaker</b><span>{labels["status"]}</span></header>',
        f'<h1>{title}</h1><section class="hero"><div class="figures">',
    ]
    for label, key in (("total", "logical_bytes"), ("review", "eligible_bytes"), ("kept", "protected_bytes")):
        parts.append(f'<div class="{label}"><div class="key">{labels[label]}</div>'
                     f'<strong>{_size(report[key])}</strong></div>')
    parts.extend(['</div>', _meter(report["logical_bytes"], report["eligible_bytes"], report["logical_bytes"]),
                  f'<p>{labels["categories"]}</p>'])
    if labels["storage_note"]:
        parts.append(f'<p class="note">{labels["storage_note"]}</p>')
    agents = report["agents"]
    parts.append(f'</section><section><div class="head"><h2>{labels["agents"]} <span>{len(agents)}</span></h2></div>')
    if not agents:
        parts.append(f'<p>{labels["empty"]}</p>')
    else:
        parts.append(f'<div class="row labels"><b></b><b></b><span>{labels["total"]}</span>'
                     f'<span>{labels["review"]}</span></div>')
        for row in agents:
            marker = ' <span class="flag">!</span>' if row["incomplete"] else ""
            meter = _meter(row["logical_bytes"], row["eligible_bytes"], agents[0]["logical_bytes"])
            parts.append(f'<div class="row"><b>{escape(row["name"])}{marker}</b>{meter}'
                         f'<span>{_size(row["logical_bytes"])}</span>'
                         f'<span class="review" data-caption="{labels["review"]}">{_size(row["eligible_bytes"])}</span></div>')
    if labels["next_step"]:
        parts.append(f'<p class="next">→ {labels["next_step"]}</p>')
    parts.append('</section><div class="checks">')
    for title, summary, actions in _checks(report, ru):
        parts.append(f'<section><h2>{title}</h2><p>{escape(summary)}</p>')
        if actions:
            parts.append('<ul>' + ''.join(f'<li>{escape(action)}</li>' for action in actions) + '</ul>')
        parts.append('</section>')
    parts.append(f'</div><footer>{labels["footer"]}</footer></main></body></html>')
    return '\n'.join(parts)


def render(report, format_name, language):
    if format_name == "json":
        return json.dumps(report, indent=2, ensure_ascii=False)
    ru = language == "ru"
    labels = _labels(report, ru)
    if format_name == "bundle":
        return json.dumps(dict(text=_text(report, labels, ru), html=_html(report, labels, ru)))
    return (_html if format_name == "html" else _text)(report, labels, ru)
