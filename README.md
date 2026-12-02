# Календарь звонков


[![hexlet-check](https://github.com/PavelKolotievskiy/ai-for-developers-project-386/actions/workflows/hexlet-check.yml/badge.svg)](https://github.com/PavelKolotievskiy/ai-for-developers-project-386/actions)

Разработайте совместно с ИИ сервис для бронирования календаря

Учебный проект Хекслета: https://ru.hexlet.io/programs/ai-for-developers
Как это должно работать: https://files.hexlet.app/a/2ipc5m

## Стек

- Python 3.12+, FastAPI, Jinja2
- SQLAlchemy 2 (async) + asyncpg, Alembic
- PostgreSQL 17
- pytest (async), httpx, ruff

## Установка

```bash
git clone https://github.com/PavelKolotievskiy/ai-for-developers-project-386.git
cd ai-for-developers-project-386

python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\Activate.ps1
make setup                           # pip install -e ".[dev]"

cp .env.example .env                 # при необходимости поправьте DATABASE_URL и TIMEZONE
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

<!-- Добавьте примеры запуска и запись asciinema — именно это смотрит работодатель -->

```bash
make dev          # uvicorn app.main:app --reload --port 8000
```

Откройте http://localhost:8000 — страница с описанием и кнопкой «Записаться».

```bash
make test         # pytest
make lint         # ruff check + ruff format --check
```

Базовый сценарий: владелец публикует доступное время для встреч, а другой пользователь выбирает свободный слот и записывается на звонок.
Сценарий пользователя - сайт Calendar состоит из 4 страниц, на каждой есть меню с кнопкой записаться и предстоящие события:
1. Страница с описанием и кнопка записаться
2. По нажатию кнопки выбирается типа события - встреча на 30 минут или встреча на 15 минут
3. После выбора типа показывается календарь с выбором даты и времени с отображением свободных слотов с учетом доступного для встреч времени и занятости.
4. После выбора даты и времени показываем страницу с выбранной датой временем и подтверждением записи с указаниием имени и email
5. При выборе предстоящих событий показываем список события с тем кто и на когад записан

### Маршруты

| Страница | URL |
| --- | --- |
| Описание сервиса | `GET /` |
| Выбор формата (15/30 минут) | `GET /book` |
| Календарь свободных слотов | `GET /book/calendar?event_type=meeting30&date=2026-12-07` |
| Подтверждение и форма имени/email | `GET /book/confirm?event_type=...&starts_at=...` |
| Сохранение записи | `POST /book` |
| Подтверждение записи | `GET /book/{id}` |
| Предстоящие события | `GET /events` |
| Проверка живости | `GET /healthz` |

## Как считается свободное время

- `availability_rules` — окна доступности владельца (день недели + промежуток в локальном времени).
- Сетка слотов строится с шагом `SLOT_STEP_MINUTES`, длина слота равна длительности выбранного формата.
- Слот не предлагается, если начинается раньше, чем через `SLOT_LEAD_MINUTES`, если пересекается с подтверждённой записью или лежит дальше `BOOKING_HORIZON_DAYS` дней.
- В БД время хранится в UTC (на PostgreSQL — `TIMESTAMPTZ`), пользователю показывается время в `TIMEZONE`.
- На PostgreSQL добавлено ограничение `EXCLUDE USING gist (tstzrange(starts_at, ends_at))`, поэтому два пользователя не могут занять одно время даже при гонке запросов.

## Переменные окружения

| Переменная | Значение по умолчанию | Назначение |
| --- | --- | --- |
| `DATABASE_URL` | `postgresql+asyncpg://postgres:postgres@localhost:5432/call_calendar` | строка подключения |
| `TIMEZONE` | `Europe/Moscow` | часовой пояс владельца и показа слотов |
| `SLOT_STEP_MINUTES` | `5` | шаг сетки слотов |
| `SLOT_LEAD_MINUTES` | `30` | минимальный запас времени до начала встречи |
| `BOOKING_HORIZON_DAYS` | `60` | насколько дней вперёд доступна запись |
| `AUTO_MIGRATE` | `true` | поднимать схемы и справочники при старте (`false` для продакшена) |
| `DEBUG` | `false` | лог SQL и подробные сообщения |

## Структура

```text
app/
├── main.py            # FastAPI-приложение, lifespan, /healthz
├── config.py          # настройки из окружения (pydantic-settings)
├── db.py              # async-движок и зависимость сессии
├── models.py          # event_types, availability_rules, bookings
├── schemas.py         # форма записи и её валидация
├── seed.py            # справочники по умолчанию
├── services/
│   ├── slots.py       # чистая логика расписания: окна, сетка, пересечения
│   └── bookings.py    # работа с БД: слоты дня, создание записи, предстоящие
├── routes/
│   ├── pages.py       # / и /events
│   └── bookings.py    # /book, /book/calendar, /book/confirm, POST /book
├── templates/         # Jinja2: base + 5 страниц
└── static/css/
alembic/versions/      # миграции
tests/                 # тесты логики, сервиса и сквозной сценарий
```

## Что настроено по умолчанию

- Форматы встреч: «Встреча на 15 минут» (`meeting15`) и «Встреча на 30 минут» (`meeting30`).
- Доступное время владельца: понедельник–пятница, 09:00–12:00 и 14:00–18:00 локального времени.

Меняются сиды в `app/seed.py`, правила расписания — в `app/services/slots.py`.

---

<details>
<summary>Автоматические тесты Хекслета</summary>

Тесты запускаются на каждый коммит. За запуск отвечает файл `.github/workflows/hexlet-check.yml` — не удаляйте и не переименовывайте ни его, ни репозиторий.

</details>

## О Хекслете

[Хекслет](https://ru.hexlet.io/) — школа программирования: авторские программы обучения с практикой, поддержкой наставников и реальными проектами, которые остаются в резюме. Этот репозиторий — один из таких проектов.
