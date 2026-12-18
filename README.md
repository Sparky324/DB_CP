# Airline Booking API

REST API системы бронирования авиабилетов: каталог рейсов и флота, пользователи и пассажиры,
бронирование с контролем квот, оплата и выпуск билетов, аналитика и аудит.
Курсовой проект по базам данных.

## Технологический стек

| Технология | Назначение |
|---|---|
| Python 3.12 | Язык приложения |
| FastAPI + Pydantic v2 | REST API, валидация, автодокументация (Swagger) |
| PostgreSQL 16 | Реляционная СУБД |
| SQLAlchemy 2.0 + psycopg 3 | Доступ к БД (параметризованный SQL, транзакции) |
| Docker / Docker Compose | Контейнеризация и оркестрация |
| pytest + httpx | API- и интеграционные тесты |
| GitHub Actions | CI: автоматический прогон тестов на каждый PR |

## Возможности

- **Пользователи и пассажиры**: регистрация, CRUD пассажиров, уникальность документов,
  хеширование паролей (PBKDF2, стандартная библиотека).
- **Каталог и флот**: авиакомпании, аэропорты, типы самолётов, борта, салоны, рейсы,
  тарифные классы — полный CRUD с поиском, сортировкой и пагинацией.
- **Бронирование**: создание с проверкой квот тарифа и занятости мест, просмотр,
  отмена (освобождает места и квоты), список билетов.
- **Оплата**: pay, confirm, pay-and-confirm; подтверждение и выпуск билетов
  выполняются функциями БД в одной транзакции.
- **Аналитика**: загрузка рейсов, популярность маршрутов, выручка авиакомпаний,
  помесячный финансовый отчёт (материализованное представление), статистика бронирований.
- **Аудит**: триггеры фиксируют INSERT/UPDATE/DELETE ключевых сущностей в audit.audit_log.
- **Импорт и генерация данных**: пакетный импорт через staging, масштабируемая генерация
  до 100 000+ бронирований с точечной очисткой.
- **Безопасность БД**: роли owner / app_user, принцип наименьших привилегий (V010).

## ER-диаграмма

```mermaid
erDiagram
    %% ===== core: справочники и флот =====
    airlines ||--o{ aircraft : "владеет"
    aircraft_types ||--o{ aircraft : "тип"
    aircraft ||--o{ cabins : "содержит"
    aircraft ||--o{ flights : "выполняет"
    airports ||--o{ flights : "вылет"
    airports ||--o{ flights : "прилёт"
    flights ||--o{ fare_classes : "тарифы"
    cabins ||--o{ fare_classes : "салон"

    %% ===== core: пользователи и бронирование =====
    users ||--o{ passengers : "профили"
    users ||--o{ bookings : "создаёт"
    bookings ||--o{ tickets : "включает"
    flights ||--o{ tickets : "рейс"
    passengers ||--o{ tickets : "пассажир"
    fare_classes ||--o{ tickets : "тариф"
    bookings ||--o{ payments : "платежи"
    tickets ||--o| boarding_passes : "талон"

    %% ===== staging / seed =====
    import_batches ||--o{ import_errors : "ошибки"
    generation_batches ||--o{ generation_records : "записи"

    airlines {
        bigint airline_id PK
        char iata_code UK
        char icao_code UK
        varchar name
        varchar country
    }
    airports {
        bigint airport_id PK
        char iata_code UK
        char icao_code UK
        varchar name
        varchar city
        varchar country
        varchar timezone
    }
    aircraft_types {
        bigint aircraft_type_id PK
        varchar manufacturer
        varchar model
        text description
    }
    aircraft {
        bigint aircraft_id PK
        bigint airline_id FK
        bigint aircraft_type_id FK
        varchar registration UK
        smallint manufacture_year
        varchar status
    }
    cabins {
        bigint cabin_id PK
        bigint aircraft_id FK
        varchar cabin_code
        varchar cabin_name
        integer seat_count
    }
    flights {
        bigint flight_id PK
        bigint airline_id FK
        bigint aircraft_id FK
        varchar flight_number
        bigint departure_airport_id FK
        bigint arrival_airport_id FK
        timestamptz scheduled_departure
        timestamptz scheduled_arrival
        timestamptz actual_departure
        timestamptz actual_arrival
        varchar status
    }
    fare_classes {
        bigint fare_class_id PK
        bigint flight_id FK
        bigint aircraft_id FK
        bigint cabin_id FK
        varchar fare_code
        varchar fare_name
        numeric price
        integer quota
    }
    users {
        bigint user_id PK
        varchar email UK
        varchar password_hash
        varchar full_name
        varchar phone
        timestamptz created_at
        varchar status
    }
    passengers {
        bigint passenger_id PK
        bigint user_id FK
        varchar first_name
        varchar last_name
        date birth_date
        varchar document_type
        varchar document_number
        varchar issuing_country
    }
    bookings {
        bigint booking_id PK
        bigint user_id FK
        varchar booking_reference UK
        varchar status
        timestamptz created_at
        timestamptz expires_at
        numeric total_amount
        char currency
    }
    tickets {
        bigint ticket_id PK
        bigint booking_id FK
        bigint flight_id FK
        bigint passenger_id FK
        bigint fare_class_id FK
        varchar seat_number
        numeric price
        varchar status
        timestamptz issued_at
    }
    payments {
        bigint payment_id PK
        bigint booking_id FK
        varchar payment_type
        varchar status
        numeric amount
        char currency
        varchar external_reference UK
        timestamptz created_at
        timestamptz completed_at
    }
    boarding_passes {
        bigint boarding_pass_id PK
        bigint ticket_id FK
        varchar boarding_group
        varchar gate
        timestamptz issued_at
        varchar status
    }
    audit_log {
        bigint audit_id PK
        varchar schema_name
        varchar table_name
        bigint record_id
        varchar operation
        jsonb old_data
        jsonb new_data
        timestamptz changed_at
        varchar changed_by
    }
    import_batches {
        bigint batch_id PK
        varchar source_name
        varchar status
        timestamptz started_at
        timestamptz finished_at
        integer total_rows
        integer successful_rows
        integer failed_rows
    }
    import_errors {
        bigint error_id PK
        bigint batch_id FK
        integer row_number
        text error_message
        jsonb raw_data
        timestamptz created_at
    }
    generation_batches {
        bigint batch_id PK
        varchar batch_key UK
        bigint random_seed
        bigint requested_count
        timestamptz created_at
    }
    generation_records {
        bigint batch_id PK
        varchar table_name PK
        bigint record_id PK
    }
```

Ключевые ограничения: уникальность документа пассажира
(document_type, document_number, issuing_country); уникальный билет
(booking_id, flight_id, passenger_id); частичный уникальный индекс
(flight_id, seat_number) для активных билетов; CHECK-constraints на статусы,
цены, квоты и расписание. Составные FK гарантируют, что тариф и салон относятся
к тому же борту, что и рейс.

## Схемы базы данных

| Схема | Таблицы | Назначение |
|---|---|---|
| core | 13 таблиц | Бизнес-сущности: флот, рейсы, тарифы, пользователи, бронирования, билеты, платежи, посадочные |
| audit | audit_log | Журнал изменений (триггеры на bookings, tickets, payments, boarding_passes, flights) |
| staging | import_batches, import_errors | Пакетный импорт данных |
| seed | generation_batches, generation_records | Учёт строк, созданных масштабируемой генерацией (для точечной очистки) |

### Миграции (db/migrations/)

| Файл | Содержимое |
|---|---|
| V001__init.sql | Схемы, 13 таблиц core + audit + staging, индексы, права |
| V002__grant_staging_delete.sql | Право DELETE на staging для app_user |
| V003__database_logic.sql | Функции confirm_booking, cancel_booking; триггеры контроля квот и пересчёта суммы; представления v_booking_details, v_flight_availability |
| V004__audit_triggers.sql | Триггеры аудита изменений |
| V005__staging_import.sql | Логика пакетного импорта |
| V006__analytics_views.sql | Аналитические представления |
| V007__generation_tracking.sql | Схема seed для учёта генерации |
| V008__analytics_materialized_view.sql | Материализованный финансовый отчёт (авиакомпания × месяц × валюта) |
| V009__performance_indexes.sql | Индексы производительности |
| V010__least_privilege_app_user.sql | Ограничение прав app_user |

### Роли БД

| Роль | Назначение |
|---|---|
| postgres | Администратор: создание БД и ролей |
| owner | Владелец объектов, миграции, генерация данных, refresh MV |
| app_user | Приложение: только необходимые операции (наименьшие привилегии) |

## Структура проекта

```text
DB_CP/
├── app/
│   ├── api/routes/        # 11 роутеров: airlines, airports, aircraft_types,
│   │                      # aircraft, cabins, flights, fare_classes,
│   │                      # users, passengers, bookings, analytics
│   ├── schemas/           # Pydantic-схемы (валидация запросов/ответов)
│   ├── services/          # Бизнес-логика: параметризованный SQL, транзакции
│   ├── config.py          # Настройки из .env (pydantic-settings)
│   ├── db.py              # Engine + сессии, зависимость get_db
│   └── main.py            # Точка входа, подключение роутеров, /health
├── db/
│   ├── init/001_roles.sh  # Создание ролей при старте контейнера БД
│   ├── migrations/        # V001–V010
│   └── analytics_queries.sql
├── docs/                  # Документация (см. ниже)
├── scripts/
│   ├── migrate.py         # Применение миграций (роль owner)
│   ├── seed_data.py       # seed / generate / cleanup
│   ├── refresh_analytics.py
│   └── performance.py     # Замеры производительности
├── tests/
│   ├── api/               # API-тесты (TestClient)
│   ├── integration/       # Схема, constraints, триггеры, аналитика, конкурентность
│   └── conftest.py        # Фикстуры: client, db_session и др.
├── .github/workflows/ci.yml
├── Dockerfile
├── docker-compose.yml
└── requirements.txt
```

## Быстрый старт (Docker Compose)

```bash
git clone https://github.com/Sparky324/DB_CP.git
cd DB_CP
cp .env.example .env
docker compose up --build
```

Сервисы: db (PostgreSQL 16) → migrate (применяет V001–V010) → app (FastAPI, порт 8000).
Контейнер приложения запускается без OWNER_DATABASE_URL — только права app_user.

Тестовые данные (сервис seed, профиль data-tools):

```bash
docker compose run --rm seed
docker compose run --rm seed --mode generate --count 100000 --seed 20261217
docker compose run --rm seed --mode cleanup
```

Остановка:

```bash
docker compose down
docker compose down -v
```

## Локальный запуск (для разработки)

```bash
pip install -r requirements.txt
python scripts/migrate.py
uvicorn app.main:app --reload
```

## API

| Ресурс | Адрес |
|---|---|
| Swagger UI | http://localhost:8000/docs |
| OpenAPI | http://localhost:8000/openapi.json |
| Health | http://localhost:8000/health |
| Health БД | http://localhost:8000/health/db |

### Пользователи и пассажиры

| Метод | Путь | Описание |
|---|---|---|
| POST | /api/users | Регистрация (201) |
| GET | /api/users/{user_id} | Информация о пользователе |
| POST | /api/passengers | Добавить пассажира (201) |
| GET | /api/passengers?user_id= | Список: поиск, сортировка, пагинация |
| GET | /api/passengers/{id} | Пассажир |
| PUT | /api/passengers/{id} | Частичное обновление |
| DELETE | /api/passengers/{id} | Удаление (204; 409, если есть билеты) |

### Бронирования, оплата, билеты

| Метод | Путь | Описание |
|---|---|---|
| POST | /api/bookings | Создать бронирование (201, статус pending) |
| GET | /api/bookings?user_id= | Список: фильтр по статусу, сортировка, пагинация |
| GET | /api/bookings/{id} | Детали + билеты |
| GET | /api/bookings/{id}/tickets | Билеты бронирования |
| POST | /api/bookings/{id}/pay | Зарегистрировать оплату (201) |
| POST | /api/bookings/{id}/confirm | Подтвердить (функция БД, билеты → issued) |
| POST | /api/bookings/{id}/pay-and-confirm | Оплата + подтверждение одной операцией (201) |
| POST | /api/bookings/{id}/cancel | Отменить (билеты → cancelled, места освобождаются) |

### Каталог и флот (CRUD + поиск/сортировка/пагинация)

/api/airlines, /api/airports, /api/aircraft-types, /api/aircraft,
/api/cabins, /api/flights, /api/fare-classes

- GET "" — список (фильтры: маршрут, дата, статус рейса; airline_id / aircraft_id / flight_id)
- POST "" — создать (201)
- GET /{id} — получить
- PATCH /{id} — обновить
- DELETE /{id} — удалить

### Аналитика (/api/analytics)

| Путь | Отчёт |
|---|---|
| GET /flight-load | Загрузка рейсов (продано/доступно мест) |
| GET /routes | Популярность маршрутов |
| GET /airline-revenue | Выручка авиакомпаний по валютам |
| GET /airline-monthly-financials | Помесячный финансовый отчёт (материализованное представление) |
| GET /booking-statistics | Статистика бронирований по дням/статусам/валютам |

Все отчёты поддерживают фильтры, сортировку и пагинацию.
Обновление MV: python scripts/refresh_analytics.py [--concurrently] (роль owner).

### Коды ошибок (по docs/api_contracts.md)

| Код | Значение |
|---|---|
| 422 | Невалидные входные данные |
| 404 | Ресурс не найден |
| 409 | Конфликт бизнес-правил (дубликат, квота, повторная отмена) |
| 5xx | Внутренние ошибки; SQL-детали клиенту не передаются |

## Основной сценарий бронирования

```text
1. POST /api/users                     → регистрация
2. POST /api/passengers                → добавить пассажира
3. GET  /api/flights                   → найти рейс и тариф
4. POST /api/bookings                  → бронирование (pending)
5. POST /api/bookings/{id}/pay         → оплата
6. POST /api/bookings/{id}/confirm     → confirmed, билеты issued
   (или шаги 5–6 одной операцией: /pay-and-confirm)
7. GET  /api/bookings/{id}/tickets     → билеты
```

Отмена (/cancel) переводит бронирование и билеты в cancelled
и освобождает квоту тарифа и места на рейсе.

## Тестирование

```bash
pip install -r requirements.txt
python -m pytest -v
```

| Каталог | Что проверяет |
|---|---|
| tests/api/ | Эндпоинты через TestClient: каталог, бронирования, оплаты, тарифы, аналитика, полный сценарий бронирования |
| tests/integration/ | Схема и ограничения БД, референциальные действия, триггеры, аналитические запросы и MV, конкурентные сценарии |
| tests/ (корень) | Health-check, конфигурация БД, seed-скрипт |

Для интеграционных тестов нужна тестовая БД PostgreSQL (TEST_DATABASE_URL).

## CI/CD

Workflow .github/workflows/ci.yml запускается на push в main и на каждый PR в main:

1. Поднимается PostgreSQL 16 (service container).
2. Создаются роли owner и app_user, применяются миграции.
3. Устанавливаются зависимости, прогоняется pytest.

Ветка main защищена: прямые пуши запрещены, слияние — только через Pull Request
с зелёным CI и ревью. Рабочий процесс: feature/*-ветка → PR → проверки → merge.

## Документация

| Файл | Содержание |
|---|---|
| docs/api_contracts.md | Контракты REST API и правила кодов ошибок |
| docs/architecture.md | Архитектура системы |
| docs/components.md | Компоненты S1–S13 |
| docs/schema-mapping.md | Соответствие схемы БД |
| docs/transactions.md | Транзакционная логика |
| docs/analytics_queries.md | SQL-отчёты и материализованное представление |
| docs/performance.md | Индексы, EXPLAIN ANALYZE, замеры |
| docs/tech_stack.md | Обоснование технологий |

## Команда (3 человека)

| Участник | Зона ответственности |
|---|---|
| Егор Епифанов (@Sparky324) | Архитектура, каталог и флот, CI/CD, аналитика, миграции, производительность |
| Ирина (@IrinaByck) | Пользователи, пассажиры, бронирования, билеты, отмена |
| Андрей | Бизнес-логика БД: функции, триггеры, аудит, пакетный импорт |

## Назначение

Проект выполнен в рамках курсовой работы по базам данных и демонстрирует проектирование
реляционной схемы, транзакционную бизнес-логику на стороне БД, REST API, автоматическое
тестирование и контейнеризированное развёртывание.