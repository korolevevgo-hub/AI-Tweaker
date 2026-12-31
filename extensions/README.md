# AI Tweaker для ИИ-агентов

[Установка по клиентам и команды для сборки на английском](INSTALL.md)

В [плагины AI Tweaker 0.4.0](https://github.com/korolevevgo-hub/AI-Tweaker/releases/tag/plugins-v0.4.0) входят три навыка и локальный MCP-сервер с шестью инструментами только для чтения. Агент сам запускает его через стандартные потоки ввода и вывода (stdio). Для готовой сборки не нужны отдельная установка Python или Node.js, запущенное приложение AI Tweaker или дополнительный ключ модели.

Установку и обнаружение навыков проверили на macOS с Apple Silicon в Codex CLI, GitHub Copilot CLI, Gemini CLI, Qwen Code и GigaCode. В Copilot CLI проверили регистрацию сервера и отдельно запустили указанный им исполняемый файл. Ниже описана проверка Antigravity CLI. Остальные варианты подготовлены по документации клиентов. Сборка локальная, без подписи Developer ID и нотариализации Apple. На других платформах работу в клиентах пока не проверяли.

## Установка

[Выберите агента и ОС на сайте](https://korolevevgo-hub.github.io/AI-Tweaker/#plugin-picker) или воспользуйтесь командой для Codex. Для установки AI Tweaker и просмотра отчёта **не нужно отдельно устанавливать Node.js или Python**. У самого агента могут быть свои требования. Если плагин подключается через командную утилиту клиента, она должна быть доступна в PATH.

Команда скачивает и запускает скрипт от имени вашего пользователя. Перед запуском проверьте его исходный код для [macOS и Linux](../site/install.sh) или [Windows](../site/install.ps1). Скрипт проверяет контрольную сумму SHA-256 архива до распаковки. Подтверждайте только понятные запросы клиента. Если система блокирует запуск или не совпадает контрольная сумма, остановитесь.

**macOS (Apple silicon или Intel) и Linux x64 · Терминал**

```sh
curl -fsSL https://korolevevgo-hub.github.io/AI-Tweaker/install.sh | sh -s -- codex
```

**Windows x64 · PowerShell**

```powershell
& ([scriptblock]::Create((irm https://korolevevgo-hub.github.io/AI-Tweaker/install.ps1))) codex
```

Вместо `codex` можно указать `agy` (Google Antigravity), `qwen`, `gigacode`, `claude`, `cursor`, `gemini` или [другой вариант](INSTALL.md#quick-start). В macOS и Linux используются sh, curl, tar с gzip, shasum или sha256sum и стандартные системные утилиты. Для Windows нужны 64-битная PowerShell 5.1 или 7, встроенные curl.exe и tar.exe.

После установки в терминале появится отчёт. Для Kimi Code и VS Code подключите подготовленную папку в самом клиенте. Для ручного подключения MCP перенесите в настройки только выведенную запись. При переходе со старого плагина или отдельного MCP сначала проверьте прежнее подключение и отключите его в клиенте. Установщик сохраняет исходные папки в `~/.local/share/ai-tweaker/plugins/0.4.0/` либо в каталоге плагинов Cursor, Vibe или OpenHands. Оставьте их на месте, пока пользуетесь подключением.

### Первый отчёт без установки плагина

**macOS и Linux · Терминал**

```sh
curl -fsSL https://korolevevgo-hub.github.io/AI-Tweaker/install.sh | sh -s -- report --lang ru --html ai-tweaker.html
```

**Windows x64 · PowerShell**

```powershell
& ([scriptblock]::Create((irm https://korolevevgo-hub.github.io/AI-Tweaker/install.ps1))) report --lang ru --html ai-tweaker.html
```

Откройте новый файл `ai-tweaker.html` в текущей папке. В нём видны размеры данных по агентам, повторы MCP и разрешения, которые стоит проверить. В категорию «К проверке» включаются полностью измеренные кэши и журналы, в том числе отладочные. Фактически освобождаемое место может отличаться. Отчёт ничего не удаляет, не запускает настроенные серверы MCP и не обращается к модели. [Пример на тестовых данных](https://korolevevgo-hub.github.io/AI-Tweaker/report.html).

Флаг `--html` можно добавить к команде установки. Без него результат выводится только в терминал. Укажите новое имя файла, чтобы сохранить ещё один отчёт. Для установки без сканирования добавьте `--no-report`, для просмотра плана установки — `--dry-run`. Сама команда всё равно скачает скрипт. Если скрипт и архив для вашей системы уже скачаны, используйте [автономную установку](INSTALL.md#first-report) с параметром `--bundle`.

### Альтернатива через npx

Если у вас уже есть Node.js 22+, npm и tar, можно выбрать прежний способ. Доступны те же клиенты и флаги.

```sh
npx https://github.com/korolevevgo-hub/AI-Tweaker/releases/download/plugins-v0.4.0/ai-tweaker-setup.tgz codex
```

### Отдельный MCP-сервер через Homebrew на macOS

[Пакет Homebrew](https://github.com/korolevevgo-hub/homebrew-tap) устанавливает сервер с шестью инструментами без навыков и не меняет настройки агентов. Для одного клиента выберите один способ подключения. Если в нём уже работает плагин AI Tweaker, регистрировать сервер второй раз не нужно.

```sh
brew install korolevevgo-hub/tap/ai-tweaker-mcp
```

Для [Codex](https://developers.openai.com/codex/mcp/) выполните в терминале следующие команды.

```sh
codex mcp add ai-tweaker -- "$(brew --prefix)/bin/ai-tweaker-mcp"
codex mcp get ai-tweaker
```

Для другого клиента со stdio запустите `ai-tweaker-mcp --config mcp` и перенесите в настройки только запись `ai-tweaker`. Подберите [формат под свой клиент](INSTALL.md#other-mcp-clients). Если клиент запрашивает команду запуска, вставьте результат `echo "$(brew --prefix)/bin/ai-tweaker-mcp"` и оставьте поле аргументов пустым. Откройте новую сессию и попросите агента вызвать `get_capabilities`.

Для обновления выполните `brew upgrade ai-tweaker-mcp` и перезапустите клиент. Перед удалением отключите сервер во всех клиентах (в Codex после ручного подключения — `codex mcp remove ai-tweaker`), затем выполните `brew uninstall ai-tweaker-mcp`.

### Плагины с тремя навыками

[Соберите пакет](#сборка-и-тестирование) и выберите один вариант подключения. Команды ниже выполняются из корня репозитория. Архивы разных клиентов распаковывайте в отдельные пустые каталоги. Не переносите исполняемый файл без папки `bin/_internal`.

| Клиент | Пакет и способ подключения |
| --- | --- |
| [Claude Code и Factory Droid](INSTALL.md#claude-code) | `claude`, локальный каталог плагинов |
| [Cursor](INSTALL.md#cursor) | `cursor`, распакованная папка плагина |
| [Gemini CLI](INSTALL.md#gemini-cli) и [Kimi Code](INSTALL.md#kimi-code) | `gemini` или `kimi`, расширение из локальной папки |
| [Google Antigravity](INSTALL.md#google-antigravity) | `antigravity`, собственный формат с файлом `mcp_config.json` |
| [Copilot CLI, VS Code, Kiro, Mistral Vibe, OpenHands, Devin CLI, Command Code](INSTALL.md#agent-plugins) | `agent-plugin`, общий формат Agent Plugins 1.0 |
| [Cline, Continue, JetBrains, Zed, OpenCode, Windsurf, Kilo Code, Amp и другие клиенты со stdio](INSTALL.md#other-mcp-clients) | `agent-plugin`, ручное подключение MCP |
| [Aider и текстовые клиенты](INSTALL.md#offline-report) | Отдельный отчёт без подключения к MCP |

Из папки распакованного `agent-plugin` запустите `./bin/ai-tweaker-mcp --config mcp`, чтобы получить готовый фрагмент JSON. Для других форматов используйте `--config vscode`, `zed`, `opencode`, `opencode-v1` или `kilo`. Команда показывает абсолютный путь к локальному серверу и не меняет настройки. Переносите только запись `ai-tweaker`, сохраняя остальные серверы.

Для отдельного отчёта запустите `./bin/ai-tweaker-mcp --report agents`, `--report mcp`, `--report permissions` или `--storage claude`. Проверьте результат перед отправкой модели. В удалённой среде сервер видит данные этой среды.

Список клиентов для подключения и список проверяемых профилей отличаются. Точные границы каждой проверки возвращает `get_capabilities`.

### Codex

Архив содержит локальный каталог плагинов Codex. При первой установке распакуйте его в постоянную папку, зарегистрируйте каталог и включите AI Tweaker.

```sh
mkdir -p "$HOME/.local/share/ai-tweaker"
tar -xzf "$PWD/artifacts/extensions/darwin-arm64/ai-tweaker-codex-0.4.0-darwin-arm64.tar.gz" -C "$HOME/.local/share/ai-tweaker"
codex plugin marketplace add "$HOME/.local/share/ai-tweaker/ai-tweaker-codex"
codex plugin add ai-tweaker@ai-tweaker-local
codex plugin list --marketplace ai-tweaker-local --json
```

Для установленного плагина поля `installed` и `enabled` должны быть равны `true`. Сохраните распакованный каталог на месте. Откройте новый локальный чат Codex. Если инструменты не появились, перезапустите приложение, как описано в [OpenAI Docs](https://developers.openai.com/plugins/build/plugins).

Для первой проверки попросите «Вызови только get_capabilities плагина AI Tweaker и перечисли его инструменты». Этот вызов возвращает версию, область работы и доступные проверки без сканирования данных агентов.

### Google Antigravity (agy)

Установите [Antigravity CLI](https://antigravity.google/docs/getting-started/?tab=cli). В команде установки для своей ОС замените `codex` на `agy` или `antigravity`. Если уже стоит версия 0.3.0, сначала проверьте локальные изменения. Клиент заменит установленную копию одноимённого плагина. Раньше в agy могли появиться только навыки без MCP-сервера.

Выполните `agy plugin list --json`. У включённого `ai-tweaker` версии 0.4.0 должны быть три навыка и сервер `ai-tweaker` в списке `mcpServers`. Команда `agy mcp list` может не показать серверы плагинов. Начните новый чат и попросите «Сравни, сколько места занимают Codex и Antigravity. Покажи, что можно очистить, ничего не удаляй».

Кеш CLI содержит историю сессий и защищён от очистки. В настольном AI Tweaker можно отдельно проверить журналы и кеши, закрыть клиенты и подтвердить перенос выбранных папок в корзину. Настройки MCP доступны в личном файле `~/.gemini/config/mcp_config.json` и проектном `.agents/mcp_config.json`. Разрешения CLI задаются в `~/.gemini/antigravity-cli/settings.json`. У приложения Antigravity отдельные настройки разрешений.

Проверили регистрацию в agy 1.6.7 на Mac с чипом Apple и вызов инструментов установленного сервера по stdio без входа в аккаунт и запросов к модели. Для отключения плагина выполните `agy plugin uninstall ai-tweaker`.

### Qwen Code и GigaCode

Оба CLI принимают архив напрямую.

#### Qwen Code

```sh
qwen extensions install "$PWD/artifacts/extensions/darwin-arm64/ai-tweaker-qwen-0.4.0-darwin-arm64.tar.gz"
qwen extensions list
qwen mcp list
```

#### GigaCode

```sh
gigacode extensions install "$PWD/artifacts/extensions/darwin-arm64/ai-tweaker-gigacode-0.4.0-darwin-arm64.tar.gz"
gigacode extensions list
gigacode mcp list
```

Подтвердите установку после проверки источника архива и запустите новую сессию клиента. В списке расширений должны появиться три навыка, а у сервера `ai-tweaker` в списке MCP должен быть статус `Connected`. При ошибке проверьте, что архив соответствует платформе и выбранному CLI. При одновременном запуске нескольких клиентов Qwen может не успеть подключиться за 10 секунд. Дождитесь окончания запуска и повторите `qwen mcp list`. Если другая копия сервера уже подключена вручную, проверьте, какой экземпляр активен.

## Что попробовать

| Навык | Пример запроса | Границы проверки |
| --- | --- | --- |
| `ai-tweaker-mcp-doctor` | «Через AI Tweaker найди дубли MCP в Qwen и GigaCode. Ничего не меняй». | Сравнивает личные настройки Qwen, GigaCode, Codex, Claude Code, Gemini CLI, Antigravity и Cursor. Содержимое манифестов установленных расширений и проектные настройки в отчёт не входят. |
| `ai-tweaker-cleanup` | «Сколько места занимают данные Claude? Покажи предварительный список очистки, оставь журналы debug». | Считает логический объём известных папок в домашнем каталоге. В предварительный список попадают только разрешённые кэши и журналы. У Qwen и GigaCode весь обнаруженный профиль защищён. |
| `ai-tweaker-security` | «Проверь, какие разрешения Codex и Claude Code стоит пересмотреть». | Проверяет личные настройки Codex, Claude Code и Antigravity CLI. Права самого Qwen и GigaCode не оценивает. |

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

Для расширений выполните `qwen extensions uninstall ai-tweaker`, `gigacode extensions uninstall ai-tweaker` или `gemini extensions uninstall ai-tweaker`. В Copilot CLI выполните `copilot plugin uninstall ai-tweaker@ai-tweaker-local`, затем `copilot plugin marketplace remove ai-tweaker-local`. Для остальных клиентов используйте менеджер плагинов. При ручном подключении уберите только добавленную запись MCP и установленные вами навыки. Если папка используется несколькими клиентами, сохраните её до отключения последнего. Перезапустите текущую сессию.

## Сборка и тестирование

Используйте отдельную среду Python 3.11 или новее. Команды для macOS из корня репозитория приведены ниже.

```sh
python3.12 -m venv build/extension-venv
source build/extension-venv/bin/activate
python -m pip install -r extensions/requirements.txt pytest
python extensions/build.py
PYTHONPATH=src python -m pytest -q extensions
node --test extensions/setup/test*.cjs
AI_TWEAKER_TEST_BINARY=build/agent-extensions/runtime/dist/ai-tweaker-mcp/ai-tweaker-mcp python -m pytest -q extensions/test_extension.py
(cd artifacts/extensions/darwin-arm64 && shasum -a 256 -c SHA256SUMS)
```

Сборщик создаёт девять архивов и файл `SHA256SUMS` в папке `artifacts/extensions/<платформа>-<архитектура>/`. Для одного клиента используйте `python extensions/build.py --client agent-plugin`, подставив нужный пакет. Доступны `codex`, `claude`, `cursor`, `gemini`, `kimi`, `qwen`, `gigacode`, `antigravity` и `agent-plugin`. У всех клиентов одинаковые исходники сервера и навыков. Сервер запускается сразу из папки с зависимостями.

Для локальной проверки установщика соберите единый архив своей платформы и используйте его без скачивания. Запускайте из корня проекта в активной среде Python. В настоящем релизе workflow `plugins.yml` собирает четыре архива, единый установщик и `SHA256SUMS`. Вариант `--local` предназначен только для проверки на своей платформе.

```sh
python extensions/build.py --bundle
python extensions/package_setup.py artifacts/extensions build/local-preview --local
npx --offline --yes --package=./build/local-preview/ai-tweaker-setup.tgz ai-tweaker-setup report --bundle build/local-preview/ai-tweaker-plugins-0.4.0-darwin-arm64.tar.gz --lang ru
```

Для проверки Gemini CLI и Copilot CLI распакуйте соответствующие архивы в разные каталоги. Передайте скрипту путь к папке с манифестом. По умолчанию он ищет установленный клиент в PATH. Если клиент вне PATH, добавьте `--gemini` или `--copilot` с путём к его исполняемому файлу.

```sh
python extensions/smoke_gemini.py /path/to/gemini/ai-tweaker
python extensions/smoke_copilot.py /path/to/agent-plugin/ai-tweaker
```

Для сборки и проверки только Codex выполните следующие команды в активной среде Python. Проверка устанавливает распакованный плагин в одноразовый профиль, вызывает все шесть инструментов через `codex app-server` и удаляет тестовую установку. Сценарий использует синтетические данные и не отправляет запросов модели.

```sh
python extensions/build.py --codex-only
test_dir="$(mktemp -d)"
tar -xzf artifacts/extensions/darwin-arm64/ai-tweaker-codex-0.4.0-darwin-arm64.tar.gz -C "$test_dir"
python extensions/smoke_codex.py "$test_dir/ai-tweaker-codex"
```

Для проверки установки Qwen Code и GigaCode используйте только доверенные тестовые архивы. Команда ниже создаёт временные домашние каталоги, автоматически подтверждает установку в них, проверяет регистрацию навыков и подключение к MCP, затем удаляет расширения. Можно передать только один из двух клиентов. Авторизация и запросы к модели для этой проверки не нужны.

```sh
python extensions/smoke_install.py --dist artifacts/extensions/darwin-arm64 \
  --qwen "$(command -v qwen)" --gigacode "$(command -v gigacode)"
```

Справочные материалы — [расширения Qwen Code](https://qwenlm.github.io/qwen-code-docs/en/users/extension/introduction/), [навыки GigaCode](https://gitverse.ru/docs/ai/ai-assistant-gigacode/gigacode-cli/skills) и [настройка MCP в GigaCode](https://gitverse.ru/docs/ai/ai-assistant-gigacode/gigacode-cli/mcp).
