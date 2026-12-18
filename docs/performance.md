# Исследование производительности SQL

> Отчёт сформирован `scripts/performance.py` на реальных замерах. Времена и планы ниже не являются оценками.

## 1. Цель

Сравнить планы и фактическую стоимость характерных операций бронирования авиабилетов до и после индексов из V009; отдельно измерить цену записи. Эксперименты выполняются только в трёх одноразовых БД: исходной экспериментальной базе и её двух клонах. Рабочая БД проекта не изменяется.

## 2. Тестовое окружение

- PostgreSQL: `PostgreSQL 16.16 (Debian 16.16-1.pgdg13+1) on x86_64-pc-linux-gnu, compiled by gcc (Debian 14.2.0-19) 14.2.0, 64-bit`
- Дата запуска (UTC): `2026-12-18T12:26:50.916386+00:00`
- Фиксированный seed генератора: `20261217`; размер пакета: `250`.
- Повторения каждого запроса/операции: `5` после одного неучитываемого прогрева; для сравнения приведена медиана.
- Одинаковая версия схемы V001–V009. Клоны создаются из одной заполненной базы `TEMPLATE`, поэтому до/после используют идентичные строки и значения sequence.
- `EXPLAIN (ANALYZE, BUFFERS)`; кеш прогрет перед измерениями. Числа `cost` — оценки планировщика, `Execution Time` — фактическое время исполнения PostgreSQL. Время клиентского обмена не включено в EXPLAIN.

Параметры PostgreSQL:

| Параметр | Значение | Единицы |
|---|---:|---|
| `effective_cache_size` | `524288` | `8kB` |
| `shared_buffers` | `16384` | `8kB` |
| `work_mem` | `4096` | `kB` |

## 3. Данные

Масштабируемый генератор проекта (`scripts/seed_data.py --mode generate --count 100000 --seed 20261217`) запущен в новой БД после обычного начального seed. Сгенерированы 100,000 бронирований, пассажиров, билетов и платежей; генератор создаёт отдельные рейсы/тарифы батчами по 250 записей. Затем эта БД клонирована для состояний до и после.

| Таблица | Строк в каждой БД |
|---|---:|
| `core.airlines` | 8 |
| `core.airports` | 16 |
| `core.flights` | 641 |
| `core.fare_classes` | 881 |
| `core.users` | 1,240 |
| `core.passengers` | 100,362 |
| `core.bookings` | 100,242 |
| `core.tickets` | 100,361 |
| `core.payments` | 100,192 |

## 4. Исследуемые запросы

Q1 повторяет проверку квоты тарифа перед созданием бронирования; Q2 — выборку списка подтверждённых бронирований с суммами успешных платежей, для которой V009 заявляет административный сценарий; Q3 — аналитический Q02 из `db/analytics_queries.sql` с JOIN и агрегацией. Фактические параметры разрешаются из масштабного набора в шаблонной БД и одинаково используются обоими клонами.

### Q1 — проверка квоты тарифа

```sql
SELECT COUNT(*)
FROM core.tickets
WHERE fare_class_id = %s
  AND flight_id = %s
  AND status IN (%s, %s, %s)
```

### Q2 — недавние подтверждённые бронирования с платежами

```sql
SELECT
    b.booking_id,
    b.booking_reference,
    b.total_amount,
    COALESCE(payments.paid_amount, 0) AS paid_amount
FROM core.bookings AS b
LEFT JOIN LATERAL (
    SELECT SUM(
        CASE
            WHEN p.payment_type = 'payment' THEN p.amount
            ELSE -p.amount
        END
    ) AS paid_amount
    FROM core.payments AS p
    WHERE p.booking_id = b.booking_id
      AND p.status = 'succeeded'
) AS payments ON TRUE
WHERE b.status = 'confirmed'
  AND b.created_at >= %s
ORDER BY b.created_at DESC, b.booking_id DESC
LIMIT 50
```

### Q3 — активность маршрутов по авиакомпаниям (Q02)

```sql
SELECT
    airline.airline_id,
    airline.name AS airline_name,
    departure.iata_code AS departure_airport,
    arrival.iata_code AS arrival_airport,
    COUNT(DISTINCT f.flight_id) AS flight_count,
    COUNT(DISTINCT t.ticket_id)
        FILTER (WHERE b.booking_id IS NOT NULL) AS active_ticket_count,
    COUNT(DISTINCT b.booking_id) AS active_booking_count
FROM core.flights AS f
JOIN core.airlines AS airline
    ON airline.airline_id = f.airline_id
JOIN core.airports AS departure
    ON departure.airport_id = f.departure_airport_id
JOIN core.airports AS arrival
    ON arrival.airport_id = f.arrival_airport_id
LEFT OUTER JOIN core.tickets AS t
    ON t.flight_id = f.flight_id
   AND t.status IN (%s, %s, %s)
LEFT OUTER JOIN core.bookings AS b
    ON b.booking_id = t.booking_id
   AND b.status IN ('pending', 'confirmed', 'partially_refunded')
WHERE f.status <> 'cancelled'
GROUP BY
    airline.airline_id,
    airline.name,
    departure.iata_code,
    arrival.iata_code
HAVING COUNT(DISTINCT t.ticket_id)
    FILTER (WHERE b.booking_id IS NOT NULL) > 0
ORDER BY airline.name, departure.iata_code, arrival.iata_code
```

## 5. SELECT: планы и сравнение

Медианы взяты по указанному числу измерений. `Shared` — shared hit/read на корневом узле плана; `Temp` — временные блоки чтения/записи сортировок. Оценочные и фактические строки показаны в виде `plan rows / actual rows × loops`. Scan и использованные индексы собраны по всем узлам медианного плана.

| Запрос | Состояние | Planning, ms | Execution, ms (медиана) | Cost startup..total | Строки plan/actual×loops | Scan nodes | Shared hit/read | Temp read/write | Индексы |
|---|---|---:|---:|---|---|---|---:|---:|---|
| Q1 — проверка квоты тарифа | До | 0.035 | 0.045 | 348.01..348.02 | 1/1×1 | Index Scan | 6/0 | 0/0 | idx_tickets_fare_class |
| Q1 — проверка квоты тарифа | После | 0.038 | 0.049 | 17.07..17.08 | 1/1×1 | Bitmap Heap Scan, Bitmap Index Scan, Bitmap Index Scan | 8/0 | 0/0 | idx_tickets_flight_status, idx_tickets_fare_class_status |
| Q2 — недавние подтверждённые бронирования с платежами | До | 0.121 | 26.212 | 11235.97..11658.79 | 50/50×1 | Seq Scan, Index Scan | 3054/0 | 586/713 | idx_payments_booking |
| Q2 — недавние подтверждённые бронирования с платежами | После | 0.136 | 3.447 | 1037.86..1473.05 | 50/50×1 | Index Scan, Index Scan | 295/0 | 0/0 | idx_bookings_status_created, idx_payments_booking_status |
| Q3 — активность маршрутов по авиакомпаниям (Q02) | До | 0.545 | 171.216 | 47181.43..47264.99 | 33425/554×1 | Seq Scan, Seq Scan, Seq Scan, Seq Scan, Seq Scan, Seq Scan | 4603/0 | 816/818 | — |
| Q3 — активность маршрутов по авиакомпаниям (Q02) | После | 0.576 | 175.028 | 47216.48..47300.11 | 33454/554×1 | Seq Scan, Seq Scan, Seq Scan, Seq Scan, Seq Scan, Seq Scan | 4603/0 | 816/818 | — |

### Сводка фактического времени

| Запрос | До, ms | После, ms | Изменение после/до |
|---|---:|---:|---:|
| Q1 — проверка квоты тарифа | 0.045 | 0.049 | 1.089× |
| Q2 — недавние подтверждённые бронирования с платежами | 26.212 | 3.447 | 0.132× |
| Q3 — активность маршрутов по авиакомпаниям (Q02) | 171.216 | 175.028 | 1.022× |

### Планы до индексации

#### Q1 — проверка квоты тарифа

```text
Aggregate  (cost=348.01..348.02 rows=1 width=8) (actual time=0.040..0.040 rows=1 loops=1)
  Buffers: shared hit=6
  ->  Index Scan using idx_tickets_fare_class on tickets  (cost=0.29..348.01 rows=1 width=0) (actual time=0.004..0.032 rows=250 loops=1)
        Index Cond: (fare_class_id = '481'::smallint)
        Filter: ((flight_id = '241'::smallint) AND ((status)::text = ANY ('{booked,issued,checked_in}'::text[])))
        Buffers: shared hit=6
Planning Time: 0.035 ms
Execution Time: 0.046 ms
```

#### Q2 — недавние подтверждённые бронирования с платежами

```text
Limit  (cost=11235.97..11658.79 rows=50 width=73) (actual time=22.237..26.091 rows=50 loops=1)
  Buffers: shared hit=3054, temp read=586 written=713
  ->  Nested Loop Left Join  (cost=11235.97..858388.41 rows=100179 width=73) (actual time=22.236..26.087 rows=50 loops=1)
        Buffers: shared hit=3054, temp read=586 written=713
        ->  Gather Merge  (cost=11227.65..22645.11 rows=100179 width=41) (actual time=22.214..25.999 rows=50 loops=1)
              Workers Planned: 1
              Workers Launched: 1
              Buffers: shared hit=2905, temp read=586 written=713
              ->  Sort  (cost=10227.64..10374.96 rows=58929 width=41) (actual time=20.310..20.335 rows=480 loops=2)
                    Sort Key: b.created_at DESC, b.booking_id DESC
                    Sort Method: external merge  Disk: 3208kB
                    Buffers: shared hit=2905, temp read=586 written=713
                    Worker 0:  Sort Method: external merge  Disk: 2488kB
                    ->  Parallel Seq Scan on bookings b  (cost=0.00..3745.49 rows=58929 width=41) (actual time=0.006..6.415 rows=50096 loops=2)
                          Filter: ((created_at >= '2026-09-19 12:26:43.453525+00'::timestamp with time zone) AND ((status)::text = 'confirmed'::text))
                          Rows Removed by Filter: 24
                          Buffers: shared hit=2861
        ->  Aggregate  (cost=8.32..8.33 rows=1 width=32) (actual time=0.001..0.001 rows=1 loops=50)
              Buffers: shared hit=149
              ->  Index Scan using idx_payments_booking on payments p  (cost=0.29..8.31 rows=1 width=13) (actual time=0.001..0.001 rows=1 loops=50)
                    Index Cond: (booking_id = b.booking_id)
                    Filter: ((status)::text = 'succeeded'::text)
                    Buffers: shared hit=149
Planning Time: 0.129 ms
Execution Time: 26.692 ms
```

#### Q3 — активность маршрутов по авиакомпаниям (Q02)

```text
Sort  (cost=47181.43..47264.99 rows=33425 width=382) (actual time=169.345..169.367 rows=554 loops=1)
  Sort Key: airline.name, departure.iata_code, arrival.iata_code
  Sort Method: quicksort  Memory: 68kB
  Buffers: shared hit=4603, temp read=816 written=818
  ->  GroupAggregate  (cost=35834.04..38842.26 rows=33425 width=382) (actual time=138.007..168.996 rows=554 loops=1)
        Group Key: departure.iata_code, arrival.iata_code, airline.airline_id
        Filter: (count(DISTINCT t.ticket_id) FILTER (WHERE (b.booking_id IS NOT NULL)) > 0)
        Buffers: shared hit=4603, temp read=816 written=818
        ->  Sort  (cost=35834.04..36084.73 rows=100274 width=382) (actual time=137.834..150.502 rows=100361 loops=1)
              Sort Key: departure.iata_code, arrival.iata_code, airline.airline_id, f.flight_id
              Sort Method: external merge  Disk: 6528kB
              Buffers: shared hit=4603, temp read=816 written=818
              ->  Hash Left Join  (cost=5554.78..10021.99 rows=100274 width=382) (actual time=18.347..97.835 rows=100361 loops=1)
                    Hash Cond: (t.booking_id = b.booking_id)
                    Buffers: shared hit=4603
                    ->  Hash Join  (cost=62.43..4266.41 rows=100274 width=382) (actual time=0.137..58.155 rows=100361 loops=1)
                          Hash Cond: (f.arrival_airport_id = arrival.airport_id)
                          Buffers: shared hit=1742
                          ->  Hash Join  (cost=50.85..3975.68 rows=100274 width=374) (actual time=0.128..47.218 rows=100361 loops=1)
                                Hash Cond: (f.departure_airport_id = departure.airport_id)
                                Buffers: shared hit=1741
                                ->  Hash Join  (cost=39.28..3684.96 rows=100274 width=366) (actual time=0.124..36.283 rows=100361 loops=1)
                                      Hash Cond: (f.airline_id = airline.airline_id)
                                      Buffers: shared hit=1740
                                      ->  Hash Right Join  (cost=26.35..3400.24 rows=100274 width=48) (actual time=0.120..24.717 rows=100361 loops=1)
                                            Hash Cond: (t.flight_id = f.flight_id)
                                            Buffers: shared hit=1739
                                            ->  Seq Scan on tickets t  (cost=0.00..3108.96 rows=100274 width=24) (actual time=0.002..13.014 rows=100361 loops=1)
                                                  Filter: ((status)::text = ANY ('{booked,issued,checked_in}'::text[]))
                                                  Buffers: shared hit=1729
                                            ->  Hash  (cost=18.18..18.18 rows=654 width=32) (actual time=0.116..0.117 rows=641 loops=1)
                                                  Buckets: 1024  Batches: 1  Memory Usage: 49kB
                                                  Buffers: shared hit=10
                                                  ->  Seq Scan on flights f  (cost=0.00..18.18 rows=654 width=32) (actual time=0.002..0.070 rows=641 loops=1)
                                                        Filter: ((status)::text <> 'cancelled'::text)
                                                        Buffers: shared hit=10
                                      ->  Hash  (cost=11.30..11.30 rows=130 width=326) (actual time=0.002..0.003 rows=8 loops=1)
                                            Buckets: 1024  Batches: 1  Memory Usage: 9kB
                                            Buffers: shared hit=1
                                            ->  Seq Scan on airlines airline  (cost=0.00..11.30 rows=130 width=326) (actual time=0.001..0.002 rows=8 loops=1)
                                                  Buffers: shared hit=1
                                ->  Hash  (cost=10.70..10.70 rows=70 width=24) (actual time=0.003..0.004 rows=16 loops=1)
                                      Buckets: 1024  Batches: 1  Memory Usage: 9kB
                                      Buffers: shared hit=1
                                      ->  Seq Scan on airports departure  (cost=0.00..10.70 rows=70 width=24) (actual time=0.001..0.002 rows=16 loops=1)
                                            Buffers: shared hit=1
                          ->  Hash  (cost=10.70..10.70 rows=70 width=24) (actual time=0.008..0.008 rows=16 loops=1)
                                Buckets: 1024  Batches: 1  Memory Usage: 9kB
                                Buffers: shared hit=1
                                ->  Seq Scan on airports arrival  (cost=0.00..10.70 rows=70 width=24) (actual time=0.004..0.005 rows=16 loops=1)
                                      Buffers: shared hit=1
                    ->  Hash  (cost=4239.33..4239.33 rows=100242 width=8) (actual time=18.178..18.179 rows=100242 loops=1)
                          Buckets: 131072  Batches: 1  Memory Usage: 4940kB
                          Buffers: shared hit=2861
                          ->  Seq Scan on bookings b  (cost=0.00..4239.33 rows=100242 width=8) (actual time=0.003..10.801 rows=100242 loops=1)
                                Filter: ((status)::text = ANY ('{pending,confirmed,partially_refunded}'::text[]))
                                Buffers: shared hit=2861
Planning:
  Buffers: shared hit=39
Planning Time: 0.535 ms
Execution Time: 170.600 ms
```

### Планы после индексации

#### Q1 — проверка квоты тарифа

```text
Aggregate  (cost=17.07..17.08 rows=1 width=8) (actual time=0.041..0.041 rows=1 loops=1)
  Buffers: shared hit=8
  ->  Bitmap Heap Scan on tickets  (cost=13.05..17.07 rows=1 width=0) (actual time=0.010..0.033 rows=250 loops=1)
        Recheck Cond: ((flight_id = '241'::smallint) AND (fare_class_id = '481'::smallint))
        Filter: ((status)::text = ANY ('{booked,issued,checked_in}'::text[]))
        Heap Blocks: exact=4
        Buffers: shared hit=8
        ->  BitmapAnd  (cost=13.05..13.05 rows=1 width=0) (actual time=0.007..0.008 rows=0 loops=1)
              Buffers: shared hit=4
              ->  Bitmap Index Scan on idx_tickets_flight_status  (cost=0.00..6.40 rows=281 width=0) (actual time=0.004..0.004 rows=250 loops=1)
                    Index Cond: (flight_id = '241'::smallint)
                    Buffers: shared hit=2
              ->  Bitmap Index Scan on idx_tickets_fare_class_status  (cost=0.00..6.40 rows=281 width=0) (actual time=0.003..0.003 rows=250 loops=1)
                    Index Cond: (fare_class_id = '481'::smallint)
                    Buffers: shared hit=2
Planning Time: 0.035 ms
Execution Time: 0.048 ms
```

#### Q2 — недавние подтверждённые бронирования с платежами

```text
Limit  (cost=1037.86..1473.05 rows=50 width=72) (actual time=2.348..3.798 rows=50 loops=1)
  Buffers: shared hit=286
  ->  Nested Loop Left Join  (cost=1037.86..872982.10 rows=100179 width=72) (actual time=2.348..3.795 rows=50 loops=1)
        Buffers: shared hit=286
        ->  Gather Merge  (cost=1029.41..24716.42 rows=100179 width=40) (actual time=2.339..3.720 rows=50 loops=1)
              Workers Planned: 1
              Workers Launched: 1
              Buffers: shared hit=87
              ->  Incremental Sort  (cost=29.40..12446.27 rows=58929 width=40) (actual time=0.171..0.266 rows=158 loops=2)
                    Sort Key: b.created_at DESC, b.booking_id DESC
                    Presorted Key: b.created_at
                    Full-sort Groups: 1  Sort Method: quicksort  Average Memory: 29kB  Peak Memory: 29kB
                    Pre-sorted Groups: 2  Sort Method: quicksort  Average Memory: 25kB  Peak Memory: 25kB
                    Buffers: shared hit=87
                    Worker 0:  Full-sort Groups: 2  Sort Method: quicksort  Average Memory: 29kB  Peak Memory: 29kB
                      Pre-sorted Groups: 2  Sort Method: quicksort  Average Memory: 42kB  Peak Memory: 42kB
                    ->  Parallel Index Scan using idx_bookings_status_created on bookings b  (cost=0.29..9581.46 rows=58929 width=40) (actual time=0.017..0.093 rows=376 loops=2)
                          Index Cond: (((status)::text = 'confirmed'::text) AND (created_at >= '2026-09-19 12:26:43.453525+00'::timestamp with time zone))
                          Buffers: shared hit=27
        ->  Aggregate  (cost=8.45..8.46 rows=1 width=32) (actual time=0.001..0.001 rows=1 loops=50)
              Buffers: shared hit=199
              ->  Index Scan using idx_payments_booking_status on payments p  (cost=0.42..8.44 rows=1 width=13) (actual time=0.001..0.001 rows=1 loops=50)
                    Index Cond: ((booking_id = b.booking_id) AND ((status)::text = 'succeeded'::text))
                    Buffers: shared hit=199
Planning Time: 0.135 ms
Execution Time: 3.829 ms
```

#### Q3 — активность маршрутов по авиакомпаниям (Q02)

```text
Sort  (cost=47216.48..47300.11 rows=33454 width=382) (actual time=178.611..178.634 rows=554 loops=1)
  Sort Key: airline.name, departure.iata_code, arrival.iata_code
  Sort Method: quicksort  Memory: 68kB
  Buffers: shared hit=4603, temp read=816 written=818
  ->  GroupAggregate  (cost=35857.10..38867.93 rows=33454 width=382) (actual time=147.060..178.257 rows=554 loops=1)
        Group Key: departure.iata_code, arrival.iata_code, airline.airline_id
        Filter: (count(DISTINCT t.ticket_id) FILTER (WHERE (b.booking_id IS NOT NULL)) > 0)
        Buffers: shared hit=4603, temp read=816 written=818
        ->  Sort  (cost=35857.10..36108.00 rows=100361 width=382) (actual time=146.884..159.813 rows=100361 loops=1)
              Sort Key: departure.iata_code, arrival.iata_code, airline.airline_id, f.flight_id
              Sort Method: external merge  Disk: 6528kB
              Buffers: shared hit=4603, temp read=816 written=818
              ->  Hash Left Join  (cost=5554.78..10023.19 rows=100361 width=382) (actual time=20.356..105.731 rows=100361 loops=1)
                    Hash Cond: (t.booking_id = b.booking_id)
                    Buffers: shared hit=4603
                    ->  Hash Join  (cost=62.43..4267.38 rows=100361 width=382) (actual time=0.134..62.547 rows=100361 loops=1)
                          Hash Cond: (f.arrival_airport_id = arrival.airport_id)
                          Buffers: shared hit=1742
                          ->  Hash Join  (cost=50.85..3976.40 rows=100361 width=374) (actual time=0.124..51.630 rows=100361 loops=1)
                                Hash Cond: (f.departure_airport_id = departure.airport_id)
                                Buffers: shared hit=1741
                                ->  Hash Join  (cost=39.28..3685.42 rows=100361 width=366) (actual time=0.120..40.386 rows=100361 loops=1)
                                      Hash Cond: (f.airline_id = airline.airline_id)
                                      Buffers: shared hit=1740
                                      ->  Hash Right Join  (cost=26.35..3400.46 rows=100361 width=48) (actual time=0.115..28.798 rows=100361 loops=1)
                                            Hash Cond: (t.flight_id = f.flight_id)
                                            Buffers: shared hit=1739
                                            ->  Seq Scan on tickets t  (cost=0.00..3108.96 rows=100361 width=24) (actual time=0.002..16.936 rows=100361 loops=1)
                                                  Filter: ((status)::text = ANY ('{booked,issued,checked_in}'::text[]))
                                                  Buffers: shared hit=1729
                                            ->  Hash  (cost=18.18..18.18 rows=654 width=32) (actual time=0.112..0.113 rows=641 loops=1)
                                                  Buckets: 1024  Batches: 1  Memory Usage: 49kB
                                                  Buffers: shared hit=10
                                                  ->  Seq Scan on flights f  (cost=0.00..18.18 rows=654 width=32) (actual time=0.002..0.069 rows=641 loops=1)
                                                        Filter: ((status)::text <> 'cancelled'::text)
                                                        Buffers: shared hit=10
                                      ->  Hash  (cost=11.30..11.30 rows=130 width=326) (actual time=0.003..0.003 rows=8 loops=1)
                                            Buckets: 1024  Batches: 1  Memory Usage: 9kB
                                            Buffers: shared hit=1
                                            ->  Seq Scan on airlines airline  (cost=0.00..11.30 rows=130 width=326) (actual time=0.001..0.002 rows=8 loops=1)
                                                  Buffers: shared hit=1
                                ->  Hash  (cost=10.70..10.70 rows=70 width=24) (actual time=0.003..0.003 rows=16 loops=1)
                                      Buckets: 1024  Batches: 1  Memory Usage: 9kB
                                      Buffers: shared hit=1
                                      ->  Seq Scan on airports departure  (cost=0.00..10.70 rows=70 width=24) (actual time=0.001..0.002 rows=16 loops=1)
                                            Buffers: shared hit=1
                          ->  Hash  (cost=10.70..10.70 rows=70 width=24) (actual time=0.008..0.009 rows=16 loops=1)
                                Buckets: 1024  Batches: 1  Memory Usage: 9kB
                                Buffers: shared hit=1
                                ->  Seq Scan on airports arrival  (cost=0.00..10.70 rows=70 width=24) (actual time=0.005..0.006 rows=16 loops=1)
                                      Buffers: shared hit=1
                    ->  Hash  (cost=4239.33..4239.33 rows=100242 width=8) (actual time=20.189..20.189 rows=100242 loops=1)
                          Buckets: 131072  Batches: 1  Memory Usage: 4940kB
                          Buffers: shared hit=2861
                          ->  Seq Scan on bookings b  (cost=0.00..4239.33 rows=100242 width=8) (actual time=0.002..11.996 rows=100242 loops=1)
                                Filter: ((status)::text = ANY ('{pending,confirmed,partially_refunded}'::text[]))
                                Buffers: shared hit=2861
Planning:
  Buffers: shared hit=43
Planning Time: 0.616 ms
Execution Time: 179.418 ms
```

## 6. INSERT, UPDATE и DELETE

Для каждой операции выполнено одно неучитываемое прогревочное выполнение и затем измеряемые повторы на одной и той же строке (INSERT использует отдельные pending booking/passenger и свободный тестовый flight/fare class). Каждое выполнение производится в транзакции, которая преднамеренно откатывается; поэтому исходное состояние восстанавливается перед каждым повтором. Измеряется время вызова одного SQL-оператора клиентом через `perf_counter_ns`, включая его серверные триггеры и сетевой round trip, но без подготовки тестовых данных и COMMIT.

| Операция | До, ms (медиана) | После, ms (медиана) | После/до |
|---|---:|---:|---:|
| INSERT | 0.483 | 0.496 | 1.028× |
| UPDATE | 0.194 | 0.246 | 1.270× |
| DELETE | 0.180 | 0.192 | 1.066× |

Измерения отражают цену записи на уровне оператора с бизнес-триггерами, а не нагрузочный throughput. Небольшие различия на одиночной записи чувствительны к шуму ОС и планировщика; медиана и повторы приведены для прозрачности.

## 7. Размер исследуемых индексов

| Состояние | Индекс | Размер |
|---|---|---:|
| До | `core.idx_bookings_user_created` | 5440 kB |
| До | `core.idx_payments_booking` | 2208 kB |
| До | `core.idx_tickets_booking` | 6456 kB |
| До | `core.idx_tickets_fare_class` | 736 kB |
| До | `core.idx_tickets_passenger` | 6464 kB |
| После | `core.idx_bookings_status_created` | 2688 kB |
| После | `core.idx_bookings_user_created` | 5440 kB |
| После | `core.idx_payments_booking_status` | 3984 kB |
| После | `core.idx_tickets_booking` | 6456 kB |
| После | `core.idx_tickets_fare_class_status` | 1320 kB |
| После | `core.idx_tickets_flight_status` | 1320 kB |
| После | `core.idx_tickets_passenger` | 6464 kB |

## 8. Выводы по запросам

- **Q1 — проверка квоты тарифа.** План до использовал одиночный `idx_tickets_fare_class`; план после использовал оба новых индекса. Медиана фактического времени: 0.045 → 0.049 ms; shared blocks: 6 → 8. Planner cost: 348.02 → 17.08; на фактическое время это не дало ускорения в этом прогоне.
- **Q2 — недавние подтверждённые бронирования с платежами.** Оба новых индекса используются. Медиана снизилась с 26.212 до 3.447 ms (ускорение 7.60×), shared blocks — с 3054 до 295; Seq Scan бронирований сменился Index Scan. Этот запрос соответствует целевому сценарию списка из V009; он является административной выборкой нагрузки, а не текущим HTTP-методом пользовательского списка.
- **Q3 — активность маршрутов по авиакомпаниям (Q02).** Планировщик не использовал `idx_tickets_flight_status`; фактические строки до/после: 554/554. Сопоставьте время и блоки плана, чтобы оценить обработку JOIN и агрегации.

Q2 даёт выигрыш для пары индексов (7.60×), но опыт не разделяет вклад каждого из них. Q1 и Q3 не подтверждают ускорение ticket-индексов на этом наборе. Полное сканирование может быть предпочтительным при JOIN и обработке большей части ticket-таблицы.

## 9. Оценка V009

V001 уже создаёт `idx_tickets_fare_class (fare_class_id)` и `idx_payments_booking (booking_id)`. Новые составные ключи сохраняют их префиксный сценарий поиска и добавляют status, поэтому замена одиночных индексов в V009 не лишает запросы поиск по ведущему ключу. Это prefix-совместимость, а не доказательство ускорения.

| Индекс V009 | Фактическое использование | Вывод по этому прогону |
|---|---|---|
| `idx_tickets_fare_class_status` | Использован в плане Q1. | Фактическое время Q1 не улучшилось; cost 348.02 → 17.08, блоки 6 → 8. |
| `idx_tickets_flight_status` | Использован в плане Q1; не использован в Q3. | Отдельного улучшения на этих чтениях не показано. |
| `idx_bookings_status_created` | Использован в плане Q2. | Изменение Q2 измерено для пары индексов (7.60×); отдельный вклад не изолирован. |
| `idx_payments_booking_status` | Использован в плане Q2. | Изменение Q2 измерено для пары индексов (7.60×); отдельный вклад не изолирован. |

Два заменяемых индекса занимали 2944 kB; четыре индекса V009 — 9312 kB. При этом также добавились индексы на bookings и flight. Суммарный прирост этих замен/добавлений — 6368 kB (6.22 MiB) на данном наборе.

INSERT/UPDATE/DELETE измерены на паре «предыдущие одиночные индексы» против «все четыре индекса V009». Относительная разница медианы UPDATE — +27.0%, DELETE — +6.6%. Это измерение не устанавливает стоимость массовой записи.

Без дополнительных измерений миграция V009 не изменялась. Наблюдаемый выигрыш Q2 нельзя разложить по отдельным индексам; преимущество ticket-индексов для других точечных сценариев здесь не проверялось. Это ограничение исследования, а не заявление об ускорении.

Индексы V009 не удаляют данные или первичные/уникальные индексы. В постоянной БД их применение остаётся отдельной миграцией; данный сценарий оценивает её на клонах и не выполняет изменения в рабочей БД.

## 10. Повторение эксперимента

Из корня проекта после запуска Compose-сервисов:

```bash
docker compose run --rm --user "$(id -u):$(id -g)" -v .:/app migrate \
  python scripts/performance.py --count 100000 --seed 20261217 --repeats 5
```

Нужны права суперпользователя PostgreSQL, заданные в Compose через `POSTGRES_USER`/`POSTGRES_PASSWORD`, и доступ владельца миграций из `OWNER_DATABASE_URL`. После успешного завершения всех замеров скрипт перезаписывает `docs/performance.md`. Временные БД, созданные этим запуском, удаляются в `finally`; исходная БД остаётся нетронутой.
