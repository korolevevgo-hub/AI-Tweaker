# AI Agent Cleaner

Локальный macOS-веб-интерфейс для аудита и безопасной очистки данных AI coding agents.

## Запуск

```bash
python3 app.py
```

Откроется `http://127.0.0.1:8765`. Нажмите **Сканировать**, выберите находки и
переместите их в Корзину. Проектные файлы сканируются только после включения
соответствующего переключателя.

Поддерживаются Claude, Codex, Cursor, GitHub Copilot, Gemini CLI, Qwen Code,
GigaCode, Kimi, Aider и Continue. Каталог расширяется через
`src/ai_agent_cleaner/agents.json`.

Удаление обратимо: данные перемещаются в
`~/.Trash/AI-Agent-Cleaner/<timestamp>/`. Сервер слушает только `127.0.0.1`, а
очистка защищена случайным CSRF-токеном.

## Тесты

```bash
PYTHONPATH=src python3 -m pytest
```
