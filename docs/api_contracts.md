# REST API: реализованные маршруты

Все API-маршруты используют префикс `/api`, JSON для тел запросов и ответов,
если тело присутствует, и документируются в OpenAPI (`/docs`, `/openapi.json`).

## Каталоги и флот

| Метод | URL | Назначение |
|---|---|---|
| GET, POST | `/api/airlines` | Список и создание авиакомпаний |
| GET, PATCH, DELETE | `/api/airlines/{airline_id}` | Чтение, изменение и удаление авиакомпании |
| GET, POST | `/api/airports` | Список и создание аэропортов |
| GET, PATCH, DELETE | `/api/airports/{airport_id}` | Чтение, изменение и удаление аэропорта |
| GET, POST | `/api/aircraft` | Список и создание воздушных судов |
| GET, PATCH, DELETE | `/api/aircraft/{aircraft_id}` | Чтение, изменение и удаление воздушного судна |
| GET, POST | `/api/aircraft-types` | Список и создание типов воздушных судов |
| GET, PATCH, DELETE | `/api/aircraft-types/{aircraft_type_id}` | Чтение, изменение и удаление типа |
| GET, POST | `/api/cabins` | Список и создание салонов |
| GET, PATCH, DELETE | `/api/cabins/{cabin_id}` | Чтение, изменение и удаление салона |
| GET, POST | `/api/fare-classes` | Список и создание тарифов |
| GET, PATCH, DELETE | `/api/fare-classes/{fare_class_id}` | Чтение, изменение и удаление тарифа |

## Рейсы, пользователи и пассажиры

| Метод | URL | Назначение |
|---|---|---|
| GET, POST | `/api/flights` | Поиск/список рейсов и создание рейса |
| GET, PATCH, DELETE | `/api/flights/{flight_id}` | Чтение, изменение и удаление рейса |
| POST | `/api/users` | Создание пользователя |
| GET | `/api/users/{user_id}` | Получение пользователя |
| GET, POST | `/api/passengers` | Список и создание пассажиров |
| GET, PUT, DELETE | `/api/passengers/{passenger_id}` | Чтение, изменение и удаление пассажира |

## Бронирования

| Метод | URL | Назначение |
|---|---|---|
| GET, POST | `/api/bookings` | Список бронирований пользователя и создание бронирования |
| GET | `/api/bookings/{booking_id}` | Получение бронирования и его билетов |
| GET | `/api/bookings/{booking_id}/tickets` | Получение билетов бронирования |
| POST | `/api/bookings/{booking_id}/pay` | Регистрация оплаты |
| POST | `/api/bookings/{booking_id}/confirm` | Подтверждение после оплаты |
| POST | `/api/bookings/{booking_id}/pay-and-confirm` | Атомарные оплата, подтверждение и выпуск билетов |
| POST | `/api/bookings/{booking_id}/cancel` | Отмена бронирования |

`pay-and-confirm` возвращает HTTP 201 с объектами `payment` и `booking`.
Повторный вызов для уже подтверждённого бронирования отклоняется конфликтом;
повторная оплата и повторный выпуск билетов не выполняются.

## Аналитика и обслуживание

| Метод | URL | Назначение |
|---|---|---|
| GET | `/api/analytics/flight-load` | Загрузка рейсов и доступность мест |
| GET | `/api/analytics/routes` | Популярность маршрутов |
| GET | `/api/analytics/airline-revenue` | Стоимость активных проданных билетов по авиакомпаниям |
| GET | `/api/analytics/airline-monthly-financials` | Финансовые показатели из MATERIALIZED VIEW |
| GET | `/api/analytics/booking-statistics` | Статистика бронирований |
| GET | `/health` | Проверка приложения |
| GET | `/health/db` | Проверка соединения с базой данных |

Список `airline-monthly-financials` поддерживает фильтры `airline_id`,
`start_month`, `end_month`, `currency`, сортировку и пагинацию. Даты периода
включительны. Обновление MATERIALIZED VIEW доступно только отдельной команде
`scripts/refresh_analytics.py` с `OWNER_DATABASE_URL`; API-маршрута обновления
нет.

## Валидация, ошибки и доступ

- Ошибки валидации входных данных возвращаются с HTTP 422.
- Отсутствующие сущности возвращаются с HTTP 404.
- Конфликты бизнес-правил и целостности возвращаются с HTTP 409, если они
  обработаны соответствующим сервисом.
- Необработанные внутренние ошибки возвращаются с HTTP 500 без передачи
  клиенту текста SQL.
- Аутентификация и авторизация HTTP-маршрутов в проекте не реализованы;
  соответствующие CRUD-маршруты доступны без проверки роли или владельца
  данных. API предназначен для локальной демонстрации и не должен публиковаться
  во внешнюю сеть без отдельной защиты.
