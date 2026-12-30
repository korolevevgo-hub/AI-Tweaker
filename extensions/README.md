# AI Tweaker для Codex, Qwen Code CLI и GigaCode CLI

Версия 0.1.0, режим только для чтения. Для каждого клиента есть свой архив с тремя навыками и одним и тем же локальным сервером `ai-tweaker-mcp`. Клиент сам запускает его через стандартные потоки ввода и вывода (stdio). Для готовой сборки не нужны отдельный Python, запущенное приложение AI Tweaker или дополнительный ключ модели.

Проверено на macOS Apple Silicon с Codex CLI 0.166.0-alpha.5.1, Qwen Code 0.29.6 и GigaCode CLI 26.11.141. Сборка локальная, без подписи Developer ID и нотариализации Apple. Сборки на других платформах пока не проверены.

## Установка

Из корня репозитория выполните команды для нужного клиента. Если архив скачан отдельно, подставьте его полный путь. Сервер регистрируется вместе с плагином.

### Codex

Архив содержит локальный каталог плагинов Codex. При первой установке распакуйте его в постоянную папку, зарегистрируйте каталог и включите AI Tweaker.

```sh
mkdir -p "$HOME/.local/share/ai-tweaker"
tar -xzf "$PWD/artifacts/extensions/darwin-arm64/ai-tweaker-codex-0.1.0-darwin-arm64.tar.gz" -C "$HOME/.local/share/ai-tweaker"
codex plugin marketplace add "$HOME/.local/share/ai-tweaker/ai-tweaker-codex"
codex plugin add ai-tweaker@ai-tweaker-local
codex plugin list --marketplace ai-tweaker-local --json
```

Для установленного плагина поля `installed` и `enabled` должны быть равны `true`. Сохраните распакованный каталог на месте. Откройте новый локальный чат Codex. Если инструменты не появились, перезапустите приложение, как описано в [OpenAI Docs](https://developers.openai.com/plugins/build/plugins).

Для первой проверки попросите «Вызови только get_capabilities плагина AI Tweaker и перечисли его инструменты». Этот вызов возвращает версию, область работы и доступные проверки без сканирования данных агентов.

### Qwen Code и GigaCode

Оба CLI принимают архив напрямую.

#### Qwen Code

```sh
qwen extensions install "$PWD/artifacts/extensions/darwin-arm64/ai-tweaker-qwen-0.1.0-darwin-arm64.tar.gz"
qwen extensions list
qwen mcp list
```

#### GigaCode

```sh
gigacode extensions install "$PWD/artifacts/extensions/darwin-arm64/ai-tweaker-gigacode-0.1.0-darwin-arm64.tar.gz"
gigacode extensions list
gigacode mcp list
```

Подтвердите установку после проверки источника архива и запустите новую сессию клиента. В списке расширений должны появиться три навыка, а у сервера `ai-tweaker` в списке MCP должен быть статус `Connected`. При ошибке проверьте, что архив соответствует платформе и выбранному CLI. Если другая копия сервера уже подключена вручную, проверьте, какой экземпляр активен.

## Что попробовать

| Навык | Пример запроса | Границы проверки |
| --- | --- | --- |
| `ai-tweaker-mcp-doctor` | «Через AI Tweaker найди дубли MCP в Qwen и GigaCode. Ничего не меняй». | Сравнивает личные настройки Qwen, GigaCode, Codex, Claude Code, Gemini CLI и Cursor. Содержимое манифестов установленных расширений и проектные настройки в отчёт не входят. |
| `ai-tweaker-cleanup` | «Сколько места занимают данные Claude? Покажи предварительный список очистки, оставь журналы debug». | Считает логический объём известных папок в домашнем каталоге. В предварительный список попадают только разрешённые кэши и журналы. У Qwen и GigaCode весь обнаруженный профиль защищён. |
| `ai-tweaker-security` | «Проверь, какие разрешения Codex и Claude Code стоит пересмотреть». | Проверяет явные личные настройки этих двух агентов. Права самого Qwen и GigaCode не оценивает. |

## Какие данные получает клиент

Сервер использует локальные модули AI Tweaker. Он не запускает команды из найденных конфигураций и не открывает сетевой порт. В ответ могут попасть названия агентов, стандартные относительные имена конфигураций, номера записей, коды и описания проблем, размеры и временные идентификаторы. Полные пути профиля, команды, аргументы, URL, токены и текст файлов в отчёты не включаются.

Клиент может передать эти сводки своей модели. Права клиента на терминал и файлы настраиваются отдельно. Для использования AI Tweaker достаточно разрешить его инструменты. Запросить у сервера произвольный путь, удаление файлов или изменение настроек нельзя.

| Инструмент | Результат |
| --- | --- |
| `get_capabilities` | Версия, режим, список операций и поддерживаемые агенты |
| `list_agents` | Признаки локальных данных без проверки запущенных процессов |
| `diagnose_mcp` | Возможные дубли, конфликты, ошибки формата и риски подключения |
| `audit_permissions` | Количество проверенных и отсутствующих файлов, замечания и рекомендации |
| `scan_storage(agent)` | Размеры в байтах и временные идентификаторы кандидатов для одного агента |
| `preview_cleanup(item_ids)` | Повторная проверка выбранных папок и итоговый объём с исключением изменившихся данных |

Новый вызов `scan_storage` или перезапуск процесса отменяет прежние идентификаторы. Поле `incomplete` указывает на неполную проверку. Результат предварительного просмотра не перемещает файлы и не гарантирует, сколько места освободится на диске.

## Удаление расширения

В Codex выполните `codex plugin remove ai-tweaker@ai-tweaker-local`, затем `codex plugin marketplace remove ai-tweaker-local`. Исходная папка распакованного каталога останется на диске.

Для других клиентов выполните `qwen extensions uninstall ai-tweaker` или `gigacode extensions uninstall ai-tweaker`. Перезапустите текущую сессию.

## Сборка и тестирование

Используйте отдельную среду Python 3.11 или новее. Команды для macOS из корня репозитория приведены ниже.

```sh
python3.12 -m venv build/extension-venv
source build/extension-venv/bin/activate
python -m pip install -r extensions/requirements.txt pytest
python extensions/build.py
python -m pytest -q extensions/test_extension.py
AI_TWEAKER_TEST_BINARY=build/agent-extensions/dist/ai-tweaker-mcp python -m pytest -q extensions/test_extension.py
(cd artifacts/extensions/darwin-arm64 && shasum -a 256 -c SHA256SUMS)
```

Сборщик создаёт `qwen-extension.json` и `gigacode-extension.json` из общего шаблона. Для Codex он формирует каталог с `.agents/plugins/marketplace.json`, манифестом `.codex-plugin/plugin.json`, файлом `.mcp.json` и сервером с зависимостями в папке `bin`. Рабочий каталог сервера задан относительно установленного плагина. Все три клиента используют одни и те же исходники сервера и навыков. Архивы и контрольные суммы записываются в `artifacts/extensions/<платформа>-<архитектура>/`.

Для сборки и проверки только Codex выполните следующие команды в активной среде Python. Проверка устанавливает распакованный плагин в одноразовый профиль, вызывает все шесть инструментов через `codex app-server` и удаляет тестовую установку. Сценарий использует синтетические данные и не отправляет запросов модели.

```sh
python extensions/build.py --codex-only
test_dir="$(mktemp -d)"
tar -xzf artifacts/extensions/darwin-arm64/ai-tweaker-codex-0.1.0-darwin-arm64.tar.gz -C "$test_dir"
python extensions/smoke_codex.py "$test_dir/ai-tweaker-codex"
```

Для проверки установки Qwen Code и GigaCode используйте только доверенные тестовые архивы. Команда ниже создаёт временные домашние каталоги, автоматически подтверждает установку в них, проверяет регистрацию навыков и подключение к MCP, затем удаляет расширения. Можно передать только один из двух клиентов. Авторизация и запросы к модели для этой проверки не нужны.

```sh
python extensions/smoke_install.py --dist artifacts/extensions/darwin-arm64 \
  --qwen "$(command -v qwen)" --gigacode "$(command -v gigacode)"
```

Справочные материалы — [расширения Qwen Code](https://qwenlm.github.io/qwen-code-docs/en/users/extension/introduction/), [навыки GigaCode](https://gitverse.ru/docs/ai/ai-assistant-gigacode/gigacode-cli/skills) и [настройка MCP в GigaCode](https://gitverse.ru/docs/ai/ai-assistant-gigacode/gigacode-cli/mcp).
