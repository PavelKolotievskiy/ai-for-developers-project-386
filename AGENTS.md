# AGENTS.md — Календарь звонков

FastAPI + SQLAlchemy 2 (async) + Alembic + PostgreSQL; интерфейс — Jinja2-страницы
(`app/routes/pages.py`), JSON/HTML-бронирование — `app/routes/bookings.py`, логика слотов — `app/services/`.

## Главное

- **Не редактировать, не переименовывать и не удалять `.github/workflows/hexlet-check.yml`** —
  служебный файл Хекслета. Свои workflow можно добавлять (`ci.yml`).
- Все проверки собраны в одну команду: **`mise run check`** = lint → test → migrations
  (порядок задан `wait_for` в `mise.toml`). Её же вызывает git-хук `hooks/pre-commit`
  и GitHub Actions на каждый push. Включить хук после clone: `mise run hooks` (`core.hooksPath = hooks`).
- Деплой (Хекслет) запускает `Makefile`: `start` = `alembic upgrade head` + uvicorn на `PORT`
  (`PORT ?= 8000`). Не ломать `PORT`/`HOST` и цель `start`.

## mise: что можно забыть на Windows

- В `mise.toml` каждая задача — **одна строка** (можно через `&&`): mise 2026.12 на Windows
  выполняет многострочный `run` через cmd.exe, и строки 2+ падают. `shell = "bash"` в задаче тоже не работает.
- `mise run a ::: b` запускает задачи **параллельно** и дедуплицирует имена — не использовать
  для последовательностей (шаги миграций в CI сделаны отдельными шагами `run`).
- В YAML Actions `run:` со `::: и пробелом` без кавычек ломает парсер (`mapping values are not allowed here`).
- Нет `make`/`docker` на машине разработчика — эквиваленты: `mise run setup`,
  `mise exec -- python -m pytest ...`, либо `.venv\Scripts\python.exe -m pytest`.

## Тесты

- PostgreSQL для тестов **не нужен**: по умолчанию поднимается SQLite-файл `pytest.db`
  (см. `tests/conftest.py`). `TEST_DATABASE_URL` переключает тесты на настоящий PostgreSQL
  (так делает CI-джоба `postgres`); тесты никогда не пишут в `DATABASE_URL` (база разработки).
- `tests/test_postgres_guard.py` проверяет `EXCLUDE`-ограничение `bookings_no_overlap` —
  оно существует **только в миграции** `alembic/versions/0001_initial_schema.py`
  (в моделях его нет), поэтому требует PostgreSQL + схемы из `alembic upgrade head`,
  иначе пропускается.
- Схема поднимается один раз на сессию фикстурой `schema`; перед каждым тестом очищаются
  только строки. Session-scoped async-фикстура с pytest-asyncio даёт ScopeMismatch —
  `schema` сделана синхронной обёрткой над `asyncio.run`.

## Код, который выглядит странно, но он такой нужен

- Шаблоны не используют `url_for`: в FastAPI 0.165 обратная генерация URL не работает для
  маршрутов из `include_router` (`NoMatchFound`). Адреса лежат в `app/templating.py::URLS` —
  новый маршрут надо добавить туда.
- `AUTO_MIGRATE=true` по умолчанию: lifespan поднимает `create_all` + сеет справочники
  (`app/seed.py`). Для продакшена/деплоя — `AUTO_MIGRATE=false` и Alembic (`mise run start`).
- В `app/models.py` кастомные типы `GUID` и `UTCDateTime` — чтобы одна схема работала
  и на PostgreSQL, и на SQLite (тесты).
- Ruff игнорирует `RUF001/RUF002/RUF003` специально: комментарии и строки на русском,
  тире «–». `B008` — идиома FastAPI `Depends()` в дефолтах. Не «чинить» эти игноры.
- Сообщения коммитов — **Conventional Commits** с русским текстом: `feat:`, `fix:`
  (можно со скопом: `fix(ci):`), `chore:`, `docs:`, `test:` — как в истории репозитория.
- **Коммит ссылается на тикет**: каждый коммит указывает номер GitHub-issues —
  закрывающий коммит ставит `Closes #N`, частичный или не закрывающий — `Refs #N`
  (см. `docs/agents/issue-tracker.md`).
- `.gitattributes` нормализует всё в LF; в Windows-консоли кириллица в аргументах
  крокозябрами — коммитить через `git commit -F <файл>`.

## Частые команды

```bash
mise run dev            # сервер с автоперезагрузкой, http://127.0.0.1:8000
mise run watch          # перезапускать проверки при правке app/ и tests/
mise run check          # линтер + тесты + миграции (то же, что хук и CI)
mise run format         # ruff format + ruff check --fix
mise exec -- python -m pytest tests/test_slots.py            # один файл
mise exec -- python -m pytest tests/test_slots.py::test_name # один тест
```

Локальная разработка без Docker: `DATABASE_URL=sqlite+aiosqlite:///dev.db` (файл `dev.db`
в `.gitignore`, может содержать тестовые записи).

## Agent skills

### Issue tracker

Задачи и спецификации живут в GitHub Issues этого репозитория, все операции — через `gh` CLI.
See `docs/agents/issue-tracker.md`.

### Triage labels

Пять канонических ролей, имя лейбла = имя роли: `needs-triage`, `needs-info`, `ready-for-agent`,
`ready-for-human`, `wontfix`. See `docs/agents/triage-labels.md`.

### Domain docs

Один контекст: `GLOSSARY.md` и `docs/adr/` в корне (создаются лениво скиллом domain-modeling).
See `docs/agents/domain.md`.
