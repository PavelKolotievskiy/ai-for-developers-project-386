# Календарь звонков


[![hexlet-check](https://github.com/PavelKolotievskiy/ai-for-developers-project-386/actions/workflows/hexlet-check.yml/badge.svg)](https://github.com/PavelKolotievskiy/ai-for-developers-project-386/actions)
[![CI](https://github.com/PavelKolotievskiy/ai-for-developers-project-386/actions/workflows/ci.yml/badge.svg)](https://github.com/PavelKolotievskiy/ai-for-developers-project-386/actions/workflows/ci.yml)

Разработайте совместно с ИИ сервис для бронирования календаря

Учебный проект Хекслета: https://ru.hexlet.io/programs/ai-for-developers
Как это должно работать: https://files.hexlet.app/a/2ipc5m

## Стек

- Python 3.12+, FastAPI, Jinja2
- SQLAlchemy 2 (async) + asyncpg, Alembic
- PostgreSQL 17
- pytest (async), httpx, ruff
- mise — версии инструментов, задачи, git-хуки и фоновые процессы

## Установка

Проект собран под [mise](https://mise.jdx.dev): он ставит нужную версию Python,
задаёт `.venv`, команды проекта и git-хук.

```bash
git clone https://github.com/PavelKolotievskiy/ai-for-developers-project-386.git
cd ai-for-developers-project-386

mise install                           # Python 3.13 из mise.toml и .venv
mise run setup                         # зависимости проекта и dev-инструменты
mise run hooks                         # включить git-хук hooks/pre-commit

cp .env.example .env                   # при необходимости поправьте DATABASE_URL и TIMEZONE
mise run dev                           # сервер на http://127.0.0.1:8000
```

Если mise не используется, те же шаги через `make` (нужны `make` и Python 3.12+):

```bash
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\Activate.ps1
make setup                           # pip install -e ".[dev]"

cp .env.example .env
make db                              # PostgreSQL в docker compose
make migrate                         # alembic upgrade head
```

Windows, если нет `make` — те же команды вручную:

```powershell
python -m pip install -e ".[dev]"
docker compose up -d db
alembic upgrade head
```

## Использование

```bash
mise run dev            # сервер с автоперезагрузкой на http://127.0.0.1:8000
```

Откройте http://127.0.0.1:8000 — страница с описанием и кнопкой «Записаться».

```bash
mise run watch          # фоновый процесс: проверки перезапускаются при изменении кода
mise run start          # миграции + запуск сервера, как это делает деплой
```

## Проверки

Все проверки собраны в одну команду — её же запускает git-хук перед коммитом и
GitHub Actions на каждый push:

```bash
mise run check          # ruff + pytest + миграции Alembic
```

| Команда | Что делает |
| --- | --- |
| `mise run check` | все проверки: линтер, тесты, миграции |
| `mise run lint` | `ruff check .` и `ruff format --check .` |
| `mise run format` | форматирует код и применяет автоисправления ruff |
| `mise run test` | pytest; без `TEST_DATABASE_URL` идёт на SQLite-файле |
| `mise run migrations` | `alembic upgrade head` и откат на отдельной базе |
| `mise run migrate` | применить миграции к базе из `DATABASE_URL` |
| `mise run hooks` | включает git-хуки из каталога `hooks/` |
| `mise run setup` | ставит зависимости в `.venv` |

Хук `hooks/pre-commit` вызывает `mise run check`, поэтому коммит с красным линтером
или падающим тестом не проходит. Включить его после clone: `mise run hooks`.

CI (`.github/workflows/ci.yml`) на каждый push делает две вещи:

- `mise run check` на Ubuntu, как и локально;
- тесты и миграции на настоящем PostgreSQL — так проверяется схема из миграций
  и ограничение `EXCLUDE`, которое существует только на PostgreSQL.

То же локально, если есть Docker:

```bash
docker compose up -d db
docker compose exec db createdb -U postgres call_calendar_test
export DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost:5432/call_calendar_test
export TEST_DATABASE_URL=$DATABASE_URL
alembic upgrade head
mise run test
```

Базовый сценарий: владелец публикует доступное время для звонков, а гость выбирает свободное
время и делает запись на звонок.

Сценарий пользователя: на каждой открытой странице сайта есть меню с кнопкой «Записаться»:

1. Страница с описанием и кнопкой «Записаться», ближайшим свободным временем и часами приёма.
2. По нажатию кнопки выбирается формат звонка — те, что настроил Владелец (по умолчанию
   на 15 минут и на 30 минут).
3. После выбора формата показывается календарь с выбором даты и времени: свободное время дня
   с учётом часов приёма и уже занятых записей.
4. После выбора даты и времени показывается страница подтверждения записи с указанием имени,
   email и необязательного комментария (до 500 знаков).
5. Сохранённая запись открывается на странице подтверждения по уникальному адресу `GET /book/{id}`.

Списка чужих записей в открытой части больше нет (ADR-0002): он переехал в раздел Владельца
(`GET /owner`, `POST /owner/formats` и `GET /owner/bookings`), который существует, только если
в окружении заданы `OWNER_USERNAME` и `OWNER_PASSWORD`, и защищён HTTP Basic. Там Владелец
создаёт Формат звонка — собственный slug, название, описание и длительность в минутах — и
новый Формат сразу доступен Гостю для записи. Занятый slug Владелец получает как отказ,
который называет поле; если длительность не помещается ни в одно окно доступности, раздел
предупреждает, что такой Формат ничего не предложит, но сохраняет его. Комментарий гостя
виден только Владельцу в списке предстоящих звонков и самому гостю на его личной ссылке
`GET /book/{id}`; в открытой части сервиса чужие комментарии не появляются.

Название, описание и длительность Формата Владелец правит на странице
`GET /owner/formats/{slug}`: slug — часть ссылки Гостя и остаётся неизменным. Правка
длительности касается только нового свободного времени; интервалы уже сделанных записей
этого Формата остаются своими. Формат можно снять с продажи
(`POST /owner/formats/{slug}/sale`) — тогда Гость перестаёт его видеть: его нет ни в выборе
формата, ни в календаре, ни в ближайшем свободном моменте, а прямой запрос к нему отвечает
404 со ссылкой на список форматов. Снятие не удаляет ни формат, ни его записи: они остаются
в повестке Владельца со своим названием и длительностью, и тот же путь возвращает формат
в продажу. Удаления форматов в интерфейсе нет.

Термины, которыми описаны интерфейс и документация, зафиксированы в `GLOSSARY.md`.

### Маршруты

| Страница | URL |
| --- | --- |
| Описание сервиса | `GET /` |
| Выбор формата (15/30 минут) | `GET /book` |
| Календарь свободного времени | `GET /book/calendar?event_type=meeting30&date=2026-12-07` |
| Подтверждение и форма имени, email и комментария | `GET /book/confirm?event_type=...&starts_at=...` |
| Сохранение записи | `POST /book` |
| Подтверждение записи | `GET /book/{id}` |
| Раздел Владельца: форматы звонка | `GET /owner` (HTTP Basic) |
| Раздел Владельца: новый формат звонка | `POST /owner/formats` (HTTP Basic) |
| Раздел Владельца: правка формата | `GET /owner/formats/{slug}`, `POST /owner/formats/{slug}` (HTTP Basic) |
| Раздел Владельца: снять формат с продажи и вернуть его | `POST /owner/formats/{slug}/sale` (HTTP Basic) |
| Раздел Владельца: предстоящие звонки | `GET /owner/bookings` (HTTP Basic) |
| Проверка живости | `GET /healthz` |

Пути `/owner*` отдают 404, когда пара Владельца в окружении не задана, и 401 с подсказкой
`WWW-Authenticate`, когда учётные данные не подошли. Сессий, cookies и ролей нет.

## Как считается свободное время

- `availability_rules` — окна доступности владельца (день недели + промежуток в локальном времени).
- Сетка слотов строится с шагом `SLOT_STEP_MINUTES`, длина слота равна длительности выбранного формата.
- Слот не предлагается, если начинается раньше, чем через `SLOT_LEAD_MINUTES`, если пересекается с подтверждённой записью или лежит за пределами Окна записи `BOOKING_HORIZON_DAYS` календарных дней (сегодня включительно).
- В БД время хранится в UTC (на PostgreSQL — `TIMESTAMPTZ`), пользователю показывается время в `TIMEZONE`.
- На PostgreSQL добавлено ограничение `EXCLUDE USING gist (tstzrange(starts_at, ends_at))`, поэтому два гостя не могут занять одно время даже при гонке запросов.

## Переменные окружения

| Переменная | Значение по умолчанию | Назначение |
| --- | --- | --- |
| `DATABASE_URL` | `postgresql+asyncpg://postgres:postgres@localhost:5432/call_calendar` | строка подключения |
| `TIMEZONE` | `Europe/Moscow` | часовой пояс владельца и показа времени |
| `SLOT_STEP_MINUTES` | `5` | шаг сетки слотов |
| `SLOT_LEAD_MINUTES` | `30` | минимальный запас времени до начала звонка |
| `BOOKING_HORIZON_DAYS` | `14` | Окно записи: 14 календарных дней вперёд, сегодня включительно |
| `AUTO_MIGRATE` | `true` | поднимать схемы и справочники при старте (`false` для продакшена) |
| `DEBUG` | `false` | лог SQL и подробные сообщения |
| `OWNER_USERNAME` | пусто | логин Владельца; вместе с `OWNER_PASSWORD` включает раздел Владельца |
| `OWNER_PASSWORD` | пусто | пароль Владельца; без него раздела Владельца нет |

## Структура

```text
app/
├── main.py            # FastAPI-приложение, lifespan, /healthz
├── config.py          # настройки из окружения (pydantic-settings)
├── db.py              # async-движок и зависимость сессии
├── models.py          # event_types, availability_rules, bookings
├── schemas.py         # формы записи Гостя и создания Формата Владельцем
├── seed.py            # справочники по умолчанию
├── services/
│   ├── slots.py       # чистая логика расписания: окна, сетка, пересечения
│   ├── bookings.py    # работа с БД: слоты дня, создание записи, предстоящие
│   ├── availability.py# ближайшее свободное время и сводка окон доступности
│   └── formats.py     # новый Формат звонка: занятый slug, предел длительности
├── routes/
│   ├── pages.py       # /
│   ├── bookings.py    # /book, /book/calendar, /book/confirm, POST /book
│   └── owner.py       # /owner, /owner/formats, /owner/bookings: вход общей парой (HTTP Basic)
├── templates/         # Jinja2: base + страницы гостя + owner/ (раздел Владельца)
└── static/css/
alembic/versions/      # миграции
tests/                 # тесты логики, сервиса и сквозной сценарий
mise.toml              # версия Python, .venv и задачи проекта
hooks/pre-commit       # git-хук: вызывает mise run check перед коммитом
.github/workflows/     # ci.yml — проверки на каждый push, hexlet-check.yml — тесты Хекслета
Makefile               # те же команды без mise
```

## Что настроено по умолчанию

- Форматы звонка: «Звонок на 15 минут» (`meeting15`) и «Звонок на 30 минут» (`meeting30`).
  Дальше Форматы создаёт Владелец в своём разделе (`POST /owner/formats`): slug, название,
  описание и длительность от 1 до 480 минут.
- Доступное время владельца: понедельник–пятница, 09:00–12:00 и 14:00–18:00 локального времени.

Меняются сиды в `app/seed.py`, правила расписания — в `app/services/slots.py`.

---

<details>
<summary>Автоматические тесты Хекслета</summary>

Тесты запускаются на каждый коммит. За запуск отвечает файл `.github/workflows/hexlet-check.yml` — не удаляйте и не переименовывайте ни его, ни репозиторий.

</details>

## О Хекслете

[Хекслет](https://ru.hexlet.io/) — школа программирования: авторские программы обучения с практикой, поддержкой наставников и реальными проектами, которые остаются в резюме. Этот репозиторий — один из таких проектов.
