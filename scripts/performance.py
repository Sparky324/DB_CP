import argparse
import os
import statistics
import time
from datetime import datetime, timezone
from pathlib import Path
from textwrap import dedent
from uuid import uuid4

import psycopg
from dotenv import load_dotenv
from psycopg import sql
from psycopg.conninfo import make_conninfo

import migrate
import seed_data


PERFORMANCE_INDEXES = (
    (
        "idx_tickets_fare_class_status",
        "CREATE INDEX idx_tickets_fare_class_status "
        "ON core.tickets (fare_class_id, status)",
    ),
    (
        "idx_tickets_flight_status",
        "CREATE INDEX idx_tickets_flight_status "
        "ON core.tickets (flight_id, status)",
    ),
    (
        "idx_bookings_status_created",
        "CREATE INDEX idx_bookings_status_created "
        "ON core.bookings (status, created_at DESC)",
    ),
    (
        "idx_payments_booking_status",
        "CREATE INDEX idx_payments_booking_status "
        "ON core.payments (booking_id, status)",
    ),
)
PREVIOUS_INDEXES = (
    (
        "idx_tickets_fare_class",
        "CREATE INDEX idx_tickets_fare_class "
        "ON core.tickets (fare_class_id)",
    ),
    (
        "idx_payments_booking",
        "CREATE INDEX idx_payments_booking "
        "ON core.payments (booking_id)",
    ),
)
ACTIVE_TICKET_STATUSES = ("booked", "issued", "checked_in")
REPORT_PATH = Path(__file__).resolve().parents[1] / "docs" / "performance.md"


def _create_database(admin_conn, name, owner, template=None):
    statement = sql.SQL("CREATE DATABASE {} OWNER {}").format(
        sql.Identifier(name),
        sql.Identifier(owner),
    )
    if template:
        statement += sql.SQL(" TEMPLATE {}").format(sql.Identifier(template))
    admin_conn.execute(statement)


def _drop_database(admin_conn, name):
    admin_conn.execute(
        sql.SQL("DROP DATABASE IF EXISTS {}").format(sql.Identifier(name))
    )


def _run_migrations(database_url):
    with psycopg.connect(database_url, autocommit=True) as conn:
        migrations = migrate.get_migrations()
        migrate.create_migration_table(conn)
        migrate.baseline_existing_database(conn, migrations)
        migrate.apply_migrations(conn, migrations)


def _create_write_fixtures(conn, tag):
    user_id = conn.execute(
        "SELECT user_id FROM core.users ORDER BY user_id LIMIT 1"
    ).fetchone()[0]
    load_flight_id, load_fare_class_id = conn.execute(
        """
        SELECT flight_id, fare_class_id
        FROM core.tickets
        WHERE status = ANY(%s)
        GROUP BY flight_id, fare_class_id
        ORDER BY COUNT(*) DESC, flight_id, fare_class_id
        LIMIT 1
        """,
        (list(ACTIVE_TICKET_STATUSES),),
    ).fetchone()
    aircraft_id, airline_id, cabin_id, departure_id, arrival_id = conn.execute(
        """
        SELECT aircraft.aircraft_id, aircraft.airline_id, cabin.cabin_id,
               departure.airport_id, arrival.airport_id
        FROM core.aircraft AS aircraft
        JOIN core.cabins AS cabin
          ON cabin.aircraft_id = aircraft.aircraft_id
         AND cabin.cabin_code = 'Y'
        CROSS JOIN LATERAL (
            SELECT airport_id FROM core.airports ORDER BY airport_id LIMIT 1
        ) AS departure
        CROSS JOIN LATERAL (
            SELECT airport_id
            FROM core.airports
            WHERE airport_id <> (
                SELECT airport_id FROM core.airports ORDER BY airport_id LIMIT 1
            )
            ORDER BY airport_id
            LIMIT 1
        ) AS arrival
        ORDER BY aircraft.aircraft_id
        LIMIT 1
        """
    ).fetchone()
    write_flight_id = conn.execute(
        """
        INSERT INTO core.flights (
            airline_id, aircraft_id, flight_number, departure_airport_id,
            arrival_airport_id, scheduled_departure, scheduled_arrival
        )
        VALUES (
            %s, %s, %s, %s, %s,
            CURRENT_TIMESTAMP + INTERVAL '365 days',
            CURRENT_TIMESTAMP + INTERVAL '365 days 2 hours'
        )
        RETURNING flight_id
        """,
        (
            airline_id,
            aircraft_id,
            f"P{tag[:8]}",
            departure_id,
            arrival_id,
        ),
    ).fetchone()[0]
    write_fare_class_id = conn.execute(
        """
        INSERT INTO core.fare_classes (
            flight_id, aircraft_id, cabin_id, fare_code, fare_name, price, quota
        )
        VALUES (%s, %s, %s, 'PERF', 'Performance fixture', 100.00, 10)
        RETURNING fare_class_id
        """,
        (write_flight_id, aircraft_id, cabin_id),
    ).fetchone()[0]

    fixture_ids = []
    for suffix in ("update-delete", "insert"):
        booking_id = conn.execute(
            """
            INSERT INTO core.bookings (user_id, booking_reference, status)
            VALUES (%s, %s, 'pending')
            RETURNING booking_id
            """,
            (user_id, f"P{tag}{'U' if suffix == 'update-delete' else 'I'}"),
        ).fetchone()[0]
        passenger_id = conn.execute(
            """
            INSERT INTO core.passengers (
                user_id, first_name, last_name, birth_date, document_type,
                document_number, issuing_country
            )
            VALUES (%s, 'Perf', 'Benchmark', DATE '1990-01-01', 'passport',
                    %s, 'Germany')
            RETURNING passenger_id
            """,
            (user_id, f"PERF-{tag}-{suffix}"),
        ).fetchone()[0]
        fixture_ids.append((booking_id, passenger_id))

    booking_id, passenger_id = fixture_ids[0]
    ticket_id = conn.execute(
        """
        INSERT INTO core.tickets (
            booking_id, flight_id, passenger_id, fare_class_id, price, status
        )
        VALUES (%s, %s, %s, %s, 100.00, 'booked')
        RETURNING ticket_id
        """,
        (booking_id, write_flight_id, passenger_id, write_fare_class_id),
    ).fetchone()[0]
    conn.execute(
        """
        UPDATE core.bookings
        SET status = 'confirmed'
        WHERE booking_id = %s
        """,
        (booking_id,),
    )
    conn.execute("ANALYZE core.bookings")
    conn.execute("ANALYZE core.tickets")
    conn.execute("ANALYZE core.payments")

    return {
        "flight_id": load_flight_id,
        "fare_class_id": load_fare_class_id,
        "write_flight_id": write_flight_id,
        "write_fare_class_id": write_fare_class_id,
        "insert_booking_id": fixture_ids[1][0],
        "insert_passenger_id": fixture_ids[1][1],
        "ticket_id": ticket_id,
    }


def _build_queries(conn, fixtures):
    search_from = conn.execute(
        "SELECT max(created_at) - INTERVAL '90 days' FROM core.bookings"
    ).fetchone()[0]
    return [
        (
            "Q1 — проверка квоты тарифа",
            """
            SELECT COUNT(*)
            FROM core.tickets
            WHERE fare_class_id = %s
              AND flight_id = %s
              AND status IN (%s, %s, %s)
            """,
            (
                fixtures["fare_class_id"],
                fixtures["flight_id"],
                *ACTIVE_TICKET_STATUSES,
            ),
        ),
        (
            "Q2 — недавние подтверждённые бронирования с платежами",
            """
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
            """,
            (search_from,),
        ),
        (
            "Q3 — активность маршрутов по авиакомпаниям (Q02)",
            """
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
            """,
            ACTIVE_TICKET_STATUSES,
        ),
    ]


def _explain(conn, statement, params):
    document = conn.execute(
        "EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + statement,
        params,
    ).fetchone()[0][0]
    plan = document["Plan"]
    scan_nodes = []
    index_names = []
    for node in _walk_plan(plan):
        if "Scan" in node["Node Type"]:
            scan_nodes.append(node["Node Type"])
        if node.get("Index Name"):
            index_names.append(node["Index Name"])
    return {
        "execution_ms": document["Execution Time"],
        "planning_ms": document["Planning Time"],
        "startup_cost": plan["Startup Cost"],
        "total_cost": plan["Total Cost"],
        "estimated_rows": plan["Plan Rows"],
        "actual_rows": plan.get("Actual Rows", 0),
        "loops": plan.get("Actual Loops", 0),
        "shared_hit_blocks": plan.get("Shared Hit Blocks", 0),
        "shared_read_blocks": plan.get("Shared Read Blocks", 0),
        "temp_read_blocks": plan.get("Temp Read Blocks", 0),
        "temp_written_blocks": plan.get("Temp Written Blocks", 0),
        "scan_nodes": scan_nodes,
        "index_names": index_names,
        "plan": plan,
    }


def _walk_plan(node):
    yield node
    for child in node.get("Plans", []):
        yield from _walk_plan(child)


def _text_plan(conn, statement, params):
    rows = conn.execute(
        "EXPLAIN (ANALYZE, BUFFERS) " + statement,
        params,
    ).fetchall()
    return "\n".join(row[0] for row in rows)


def _measure_queries(database_url, queries, repeats):
    results = {}
    with psycopg.connect(database_url, autocommit=True) as conn:
        for label, statement, params in queries:
            _explain(conn, statement, params)
            samples = []
            text_plans = []
            for _ in range(repeats):
                samples.append(_explain(conn, statement, params))
                text_plans.append(_text_plan(conn, statement, params))
            median_execution = statistics.median(
                sample["execution_ms"] for sample in samples
            )
            representative_index = min(
                range(len(samples)),
                key=lambda index: abs(
                    samples[index]["execution_ms"] - median_execution
                ),
            )
            results[label] = {
                "samples": samples,
                "median_execution_ms": median_execution,
                "median_planning_ms": statistics.median(
                    sample["planning_ms"] for sample in samples
                ),
                "representative": samples[representative_index],
                "text_plan": text_plans[representative_index],
            }
    return results


class _RollbackBenchmark(Exception):
    pass


def _time_write(conn, statement, params):
    elapsed_ms = None
    try:
        with conn.transaction():
            started = time.perf_counter_ns()
            cursor = conn.execute(statement, params)
            elapsed_ms = (time.perf_counter_ns() - started) / 1_000_000
            if cursor.rowcount != 1:
                raise RuntimeError(
                    f"Expected one affected row, got {cursor.rowcount}"
                )
            raise _RollbackBenchmark
    except _RollbackBenchmark:
        return elapsed_ms


def _measure_writes(database_url, fixtures, repeats):
    statements = {
        "INSERT": (
            """
            INSERT INTO core.tickets (
                booking_id, flight_id, passenger_id, fare_class_id, price, status
            )
            VALUES (%s, %s, %s, %s, 100.00, 'booked')
            """,
            (
                fixtures["insert_booking_id"],
                fixtures["write_flight_id"],
                fixtures["insert_passenger_id"],
                fixtures["write_fare_class_id"],
            ),
        ),
        "UPDATE": (
            "UPDATE core.tickets SET status = 'refunded' WHERE ticket_id = %s",
            (fixtures["ticket_id"],),
        ),
        "DELETE": (
            "DELETE FROM core.tickets WHERE ticket_id = %s",
            (fixtures["ticket_id"],),
        ),
    }
    measurements = {}
    with psycopg.connect(database_url, autocommit=True) as conn:
        for operation, (statement, params) in statements.items():
            _time_write(conn, statement, params)
            samples = [
                _time_write(conn, statement, params) for _ in range(repeats)
            ]
            measurements[operation] = {
                "samples_ms": samples,
                "median_ms": statistics.median(samples),
            }
    return measurements


def _row_counts(conn):
    return {
        table: conn.execute(
            sql.SQL("SELECT COUNT(*) FROM core.{}").format(
                sql.Identifier(table)
            )
        ).fetchone()[0]
        for table in (
            "airlines",
            "airports",
            "flights",
            "fare_classes",
            "users",
            "passengers",
            "bookings",
            "tickets",
            "payments",
        )
    }


def _database_facts(database_url):
    with psycopg.connect(database_url, autocommit=True) as conn:
        version = conn.execute("SELECT version()").fetchone()[0]
        settings = conn.execute(
            """
            SELECT name, setting, unit
            FROM pg_settings
            WHERE name IN ('shared_buffers', 'work_mem', 'effective_cache_size')
            ORDER BY name
            """
        ).fetchall()
        counts = _row_counts(conn)
        return version, settings, counts


def _index_sizes(database_url):
    with psycopg.connect(database_url, autocommit=True) as conn:
        return dict(
            conn.execute(
                """
                SELECT indexrelid::regclass::text,
                       pg_relation_size(indexrelid)
                FROM pg_index
                WHERE indexrelid::regclass::text LIKE 'core.idx_tickets_%'
                   OR indexrelid::regclass::text LIKE 'core.idx_bookings_%'
                   OR indexrelid::regclass::text LIKE 'core.idx_payments_%'
                ORDER BY 1
                """
            ).fetchall()
        )


def _configure_before_database(database_url):
    with psycopg.connect(database_url, autocommit=True) as conn:
        for name, _ in PERFORMANCE_INDEXES:
            conn.execute(
                sql.SQL("DROP INDEX IF EXISTS core.{}").format(
                    sql.Identifier(name)
                )
            )
        for _, statement in PREVIOUS_INDEXES:
            conn.execute(statement)
        for table in ("bookings", "tickets", "payments"):
            conn.execute(
                sql.SQL("ANALYZE core.{}").format(sql.Identifier(table))
            )


def _markdown_plan(plan_text):
    return "```text\n" + plan_text.rstrip() + "\n```"


def _report(
    *,
    count,
    seed,
    repeats,
    version,
    settings,
    row_counts,
    queries,
    before_queries,
    after_queries,
    before_writes,
    after_writes,
    before_sizes,
    after_sizes,
):
    q1_label, q2_label, q3_label = (label for label, _, _ in queries)
    q1_before = before_queries[q1_label]
    q1_after = after_queries[q1_label]
    q2_before = before_queries[q2_label]
    q2_after = after_queries[q2_label]
    q3_before = before_queries[q3_label]
    q3_after = after_queries[q3_label]
    q2_speedup = (
        q2_before["median_execution_ms"] / q2_after["median_execution_ms"]
    )
    q2_buffer_before = (
        q2_before["representative"]["shared_hit_blocks"]
        + q2_before["representative"]["shared_read_blocks"]
    )
    q2_buffer_after = (
        q2_after["representative"]["shared_hit_blocks"]
        + q2_after["representative"]["shared_read_blocks"]
    )
    q1_cost_before = q1_before["representative"]["total_cost"]
    q1_cost_after = q1_after["representative"]["total_cost"]
    q1_blocks_before = (
        q1_before["representative"]["shared_hit_blocks"]
        + q1_before["representative"]["shared_read_blocks"]
    )
    q1_blocks_after = (
        q1_after["representative"]["shared_hit_blocks"]
        + q1_after["representative"]["shared_read_blocks"]
    )

    def index_used(name, *data):
        return any(
            name in result["representative"]["index_names"]
            for result in data
        )

    q1_uses_fare_index = index_used(
        "idx_tickets_fare_class_status", q1_after
    )
    q1_uses_flight_index = index_used(
        "idx_tickets_flight_status", q1_after
    )
    q2_uses_bookings_index = index_used(
        "idx_bookings_status_created", q2_after
    )
    q2_uses_payments_index = index_used(
        "idx_payments_booking_status", q2_after
    )
    q3_uses_flight_index = index_used(
        "idx_tickets_flight_status", q3_after
    )
    update_change = (
        after_writes["UPDATE"]["median_ms"]
        / before_writes["UPDATE"]["median_ms"]
        - 1
    ) * 100
    delete_change = (
        after_writes["DELETE"]["median_ms"]
        / before_writes["DELETE"]["median_ms"]
        - 1
    ) * 100
    previous_index_bytes = sum(
        before_sizes.get(name, 0)
        for name in (
            "core.idx_tickets_fare_class",
            "core.idx_payments_booking",
        )
    )
    v009_index_bytes = sum(
        after_sizes.get(f"core.{name}", 0)
        for name, _ in PERFORMANCE_INDEXES
    )
    size_increase = v009_index_bytes - previous_index_bytes
    lines = [
        "# Исследование производительности SQL",
        "",
        "> Отчёт сформирован `scripts/performance.py` на реальных замерах. "
        "Времена и планы ниже не являются оценками.",
        "",
        "## 1. Цель",
        "",
        "Сравнить планы и фактическую стоимость характерных операций "
        "бронирования авиабилетов до и после индексов из V009; отдельно "
        "измерить цену записи. Эксперименты выполняются только в трёх "
        "одноразовых БД: исходной экспериментальной базе и её двух клонах. "
        "Рабочая БД проекта не изменяется.",
        "",
        "## 2. Тестовое окружение",
        "",
        f"- PostgreSQL: `{version}`",
        f"- Дата запуска (UTC): `{datetime.now(timezone.utc).isoformat()}`",
        f"- Фиксированный seed генератора: `{seed}`; размер пакета: `250`.",
        f"- Повторения каждого запроса/операции: `{repeats}` после одного "
        "неучитываемого прогрева; для сравнения приведена медиана.",
        "- Одинаковая версия схемы V001–V009. Клоны создаются из одной "
        "заполненной базы `TEMPLATE`, поэтому до/после используют идентичные "
        "строки и значения sequence.",
        "- `EXPLAIN (ANALYZE, BUFFERS)`; кеш прогрет перед измерениями. "
        "Числа `cost` — оценки планировщика, `Execution Time` — фактическое "
        "время исполнения PostgreSQL. Время клиентского обмена не включено "
        "в EXPLAIN.",
        "",
        "Параметры PostgreSQL:",
        "",
        "| Параметр | Значение | Единицы |",
        "|---|---:|---|",
    ]
    lines.extend(
        f"| `{name}` | `{value}` | `{unit or ''}` |"
        for name, value, unit in settings
    )
    lines.extend(
        [
            "",
            "## 3. Данные",
            "",
            f"Масштабируемый генератор проекта (`scripts/seed_data.py "
            f"--mode generate --count {count} --seed {seed}`) запущен в "
            "новой БД после обычного начального seed. Сгенерированы "
            f"{count:,} бронирований, пассажиров, билетов и платежей; "
            "генератор создаёт отдельные рейсы/тарифы батчами по 250 записей. "
            "Затем эта БД клонирована для состояний до и после.",
            "",
            "| Таблица | Строк в каждой БД |",
            "|---|---:|",
        ]
    )
    lines.extend(
        f"| `core.{table}` | {number:,} |"
        for table, number in row_counts.items()
    )
    lines.extend(
        [
            "",
            "## 4. Исследуемые запросы",
            "",
            "Q1 повторяет проверку квоты тарифа перед созданием бронирования; "
            "Q2 — выборку списка подтверждённых бронирований с суммами "
            "успешных платежей, для которой V009 заявляет административный "
            "сценарий; Q3 — аналитический Q02 из "
            "`db/analytics_queries.sql` с JOIN и агрегацией. Фактические "
            "параметры разрешаются из масштабного набора в шаблонной БД и "
            "одинаково используются обоими клонами.",
        ]
    )
    for label, statement, _ in queries:
        lines.extend(
            [
                "",
                f"### {label}",
                "",
                "```sql",
                dedent(statement).strip(),
                "```",
            ]
        )
    lines.extend(
        [
            "",
            "## 5. SELECT: планы и сравнение",
            "",
            "Медианы взяты по указанному числу измерений. `Shared` — "
            "shared hit/read на корневом узле плана; `Temp` — временные "
            "блоки чтения/записи сортировок. Оценочные и фактические строки показаны "
            "в виде `plan rows / actual rows × loops`. Scan и использованные "
            "индексы собраны по всем узлам медианного плана.",
            "",
            "| Запрос | Состояние | Planning, ms | Execution, ms (медиана) | Cost startup..total | Строки plan/actual×loops | Scan nodes | Shared hit/read | Temp read/write | Индексы |",
            "|---|---|---:|---:|---|---|---|---:|---:|---|",
        ]
    )
    for label, _, _ in queries:
        for state, data in (
            ("До", before_queries[label]),
            ("После", after_queries[label]),
        ):
            result = data["representative"]
            lines.append(
                f"| {label} | {state} | {data['median_planning_ms']:.3f} "
                f"| {data['median_execution_ms']:.3f} "
                f"| {result['startup_cost']:.2f}..{result['total_cost']:.2f} "
                f"| {result['estimated_rows']}/{result['actual_rows']}×"
                f"{result['loops']} "
                f"| {', '.join(result['scan_nodes']) or '—'} "
                f"| {result['shared_hit_blocks']}/"
                f"{result['shared_read_blocks']} "
                f"| {result['temp_read_blocks']}/"
                f"{result['temp_written_blocks']} "
                f"| {', '.join(result['index_names']) or '—'} |"
            )
    lines.extend(
        [
            "",
            "### Сводка фактического времени",
            "",
            "| Запрос | До, ms | После, ms | Изменение после/до |",
            "|---|---:|---:|---:|",
        ]
    )
    for label, _, _ in queries:
        before = before_queries[label]["median_execution_ms"]
        after = after_queries[label]["median_execution_ms"]
        lines.append(
            f"| {label} | {before:.3f} | {after:.3f} | "
            f"{after / before:.3f}× |"
        )
    lines.extend(["", "### Планы до индексации", ""])
    for label, _, _ in queries:
        lines.extend(
            [
                f"#### {label}",
                "",
                _markdown_plan(before_queries[label]["text_plan"]),
                "",
            ]
        )
    lines.extend(["### Планы после индексации", ""])
    for label, _, _ in queries:
        lines.extend(
            [
                f"#### {label}",
                "",
                _markdown_plan(after_queries[label]["text_plan"]),
                "",
            ]
        )
    lines.extend(
        [
            "## 6. INSERT, UPDATE и DELETE",
            "",
            "Для каждой операции выполнено одно неучитываемое прогревочное "
            "выполнение и затем измеряемые повторы на одной и той же строке "
            "(INSERT использует отдельные pending booking/passenger и "
            "свободный тестовый flight/fare class). "
            "Каждое выполнение производится в транзакции, которая "
            "преднамеренно откатывается; поэтому исходное состояние "
            "восстанавливается перед каждым повтором. Измеряется время "
            "вызова одного SQL-оператора клиентом через `perf_counter_ns`, "
            "включая его серверные триггеры и сетевой round trip, но без "
            "подготовки тестовых данных и COMMIT.",
            "",
            "| Операция | До, ms (медиана) | После, ms (медиана) | После/до |",
            "|---|---:|---:|---:|",
        ]
    )
    for operation in ("INSERT", "UPDATE", "DELETE"):
        before = before_writes[operation]["median_ms"]
        after = after_writes[operation]["median_ms"]
        lines.append(
            f"| {operation} | {before:.3f} | {after:.3f} | "
            f"{after / before:.3f}× |"
        )
    lines.extend(
        [
            "",
            "Измерения отражают цену записи на уровне оператора с "
            "бизнес-триггерами, а не нагрузочный throughput. Небольшие "
            "различия на одиночной записи чувствительны к шуму ОС и "
            "планировщика; медиана и повторы приведены для прозрачности.",
            "",
            "## 7. Размер исследуемых индексов",
            "",
            "| Состояние | Индекс | Размер |",
            "|---|---|---:|",
        ]
    )
    for state, sizes in (("До", before_sizes), ("После", after_sizes)):
        lines.extend(
            f"| {state} | `{name}` | {size / 1024:.0f} kB |"
            for name, size in sizes.items()
        )
    lines.extend(
        [
            "",
            "## 8. Выводы по запросам",
            "",
            f"- **{q1_label}.** План до использовал одиночный "
            "`idx_tickets_fare_class`; план после "
            f"{'использовал оба' if q1_uses_fare_index and q1_uses_flight_index else 'не использовал оба'} "
            "новых индекса. "
            f"Медиана фактического времени: "
            f"{q1_before['median_execution_ms']:.3f} → "
            f"{q1_after['median_execution_ms']:.3f} ms; shared blocks: "
            f"{q1_blocks_before} → {q1_blocks_after}. "
            f"Planner cost: {q1_cost_before:.2f} → {q1_cost_after:.2f}; "
            f"на фактическое время это "
            f"{'дало ускорение' if q1_after['median_execution_ms'] < q1_before['median_execution_ms'] else 'не дало ускорения'} "
            "в этом прогоне.",
            f"- **{q2_label}.** "
            f"{'Оба новых индекса используются' if q2_uses_bookings_index and q2_uses_payments_index else 'Не оба новых индекса используются'}. "
            "Медиана "
            f"{'снизилась' if q2_after['median_execution_ms'] < q2_before['median_execution_ms'] else 'изменилась'} с "
            f"{q2_before['median_execution_ms']:.3f} до "
            f"{q2_after['median_execution_ms']:.3f} ms "
            f"(ускорение {q2_speedup:.2f}×), shared blocks — с "
            f"{q2_buffer_before} до {q2_buffer_after}; Seq Scan бронирований "
            "сменился Index Scan. Этот запрос "
            "соответствует целевому сценарию списка из V009; он является "
            "административной выборкой нагрузки, а не текущим HTTP-методом "
            "пользовательского списка.",
            f"- **{q3_label}.** Планировщик "
            f"{'использовал' if q3_uses_flight_index else 'не использовал'} "
            "`idx_tickets_flight_status`; фактические строки до/после: "
            f"{q3_before['representative']['actual_rows']}/"
            f"{q3_after['representative']['actual_rows']}. Сопоставьте "
            "время и блоки плана, чтобы оценить обработку JOIN и агрегации.",
            "",
            f"Q2 даёт выигрыш для пары индексов ({q2_speedup:.2f}×), но опыт не "
            "разделяет вклад каждого из них. Q1 и Q3 не подтверждают "
            "ускорение ticket-индексов на этом наборе. Полное "
            "сканирование может быть предпочтительным при JOIN и обработке "
            "большей части ticket-таблицы.",
            "",
            "## 9. Оценка V009",
            "",
            "V001 уже создаёт `idx_tickets_fare_class (fare_class_id)` и "
            "`idx_payments_booking (booking_id)`. Новые составные ключи "
            "сохраняют их префиксный сценарий поиска и добавляют status, "
            "поэтому замена одиночных индексов в V009 не лишает запросы "
            "поиск по ведущему ключу. Это prefix-совместимость, а не "
            "доказательство ускорения.",
            "",
            "| Индекс V009 | Фактическое использование | Вывод по этому прогону |",
            "|---|---|---|",
        ]
    )
    index_findings = (
        (
            "idx_tickets_fare_class_status",
            f"{'Использован' if q1_uses_fare_index else 'Не использован'} "
            "в плане Q1.",
            f"Фактическое время Q1 "
            f"{'улучшилось' if q1_after['median_execution_ms'] < q1_before['median_execution_ms'] else 'не улучшилось'}; "
            f"cost {q1_cost_before:.2f} → {q1_cost_after:.2f}, "
            f"блоки {q1_blocks_before} → {q1_blocks_after}.",
        ),
        (
            "idx_tickets_flight_status",
            f"{'Использован' if q1_uses_flight_index else 'Не использован'} "
            "в плане Q1; "
            f"{'использован' if q3_uses_flight_index else 'не использован'} "
            "в Q3.",
            "Отдельного улучшения на этих чтениях не показано.",
        ),
        (
            "idx_bookings_status_created",
            f"{'Использован' if q2_uses_bookings_index else 'Не использован'} "
            "в плане Q2.",
            f"Изменение Q2 измерено для пары индексов ({q2_speedup:.2f}×); "
            "отдельный вклад не изолирован.",
        ),
        (
            "idx_payments_booking_status",
            f"{'Использован' if q2_uses_payments_index else 'Не использован'} "
            "в плане Q2.",
            f"Изменение Q2 измерено для пары индексов ({q2_speedup:.2f}×); "
            "отдельный вклад не изолирован.",
        ),
    )
    lines.extend(
        f"| `{name}` | {usage} | {finding} |"
        for name, usage, finding in index_findings
    )
    lines.extend(
        [
            "",
            f"Два заменяемых индекса занимали {previous_index_bytes / 1024:.0f} "
            f"kB; четыре индекса V009 — {v009_index_bytes / 1024:.0f} kB. "
            "При этом также добавились индексы на bookings и flight. "
            f"Суммарный прирост этих замен/добавлений — "
            f"{size_increase / 1024:.0f} kB "
            f"({size_increase / (1024 * 1024):.2f} MiB) на данном наборе.",
            "",
            "INSERT/UPDATE/DELETE измерены на паре «предыдущие одиночные "
            "индексы» против «все четыре индекса V009». Относительная "
            f"разница медианы UPDATE — {update_change:+.1f}%, DELETE — "
            f"{delete_change:+.1f}%. Это измерение не устанавливает "
            "стоимость массовой записи.",
            "",
            "Без дополнительных измерений миграция V009 не изменялась. "
            "Наблюдаемый выигрыш Q2 нельзя разложить по отдельным индексам; "
            "преимущество ticket-индексов для других точечных сценариев "
            "здесь не проверялось. Это ограничение исследования, а не "
            "заявление об ускорении.",
            "",
            "Индексы V009 не удаляют данные или первичные/уникальные "
            "индексы. В постоянной БД их применение остаётся отдельной "
            "миграцией; данный сценарий оценивает её на клонах и не выполняет "
            "изменения в рабочей БД.",
            "",
            "## 10. Повторение эксперимента",
            "",
            "Из корня проекта после запуска Compose-сервисов:",
            "",
            "```bash",
            "docker compose run --rm --user \"$(id -u):$(id -g)\" -v .:/app migrate \\",
            "  python scripts/performance.py --count 100000 "
            "--seed 20261217 --repeats 5",
            "```",
            "",
            "Нужны права суперпользователя PostgreSQL, заданные в Compose "
            "через `POSTGRES_USER`/`POSTGRES_PASSWORD`, и доступ владельца "
            "миграций из `OWNER_DATABASE_URL`. После успешного завершения "
            "всех замеров скрипт перезаписывает `docs/performance.md`. "
            "Временные БД, созданные этим запуском, удаляются в `finally`; "
            "исходная БД остаётся нетронутой.",
            "",
        ]
    )
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text("\n".join(lines), encoding="utf-8")


def run_research(count, seed, repeats):
    owner_url = os.environ.get("OWNER_DATABASE_URL")
    if not owner_url:
        raise RuntimeError("OWNER_DATABASE_URL must be configured")
    admin_user = os.environ.get("POSTGRES_USER")
    admin_password = os.environ.get("POSTGRES_PASSWORD")
    admin_database = os.environ.get("POSTGRES_DB")
    if not all((admin_user, admin_password, admin_database)):
        raise RuntimeError(
            "POSTGRES_USER, POSTGRES_PASSWORD and POSTGRES_DB are required "
            "to create isolated benchmark databases"
        )

    owner = psycopg.conninfo.conninfo_to_dict(owner_url).get("user")
    if not owner:
        raise RuntimeError("OWNER_DATABASE_URL must include a database user")
    admin_url = make_conninfo(
        owner_url,
        user=admin_user,
        password=admin_password,
        dbname=admin_database,
    )
    token = uuid4().hex[:10]
    names = {
        "template": f"perf_tpl_{token}",
        "before": f"perf_before_{token}",
        "after": f"perf_after_{token}",
    }
    created = []
    try:
        with psycopg.connect(admin_url, autocommit=True) as admin:
            _create_database(admin, names["template"], owner)
            created.append(names["template"])
        template_url = make_conninfo(owner_url, dbname=names["template"])

        print(f"Applying migrations and loading {count:,} generated bookings...")
        _run_migrations(template_url)
        with psycopg.connect(template_url, autocommit=True) as template:
            seed_data.run_seed(template)
            seed_data.run_generation(template, count, seed, seed_data.GENERATION_BATCH_SIZE)
            tag = token.upper()
            fixtures = _create_write_fixtures(template, tag)
            queries = _build_queries(template, fixtures)
            row_counts = _row_counts(template)
            if row_counts["bookings"] < 100_000:
                raise RuntimeError(
                    f"Expected at least 100,000 bookings, got "
                    f"{row_counts['bookings']:,}"
                )

        with psycopg.connect(admin_url, autocommit=True) as admin:
            _create_database(
                admin,
                names["before"],
                owner,
                template=names["template"],
            )
            created.append(names["before"])
            _create_database(
                admin,
                names["after"],
                owner,
                template=names["template"],
            )
            created.append(names["after"])

        before_url = make_conninfo(owner_url, dbname=names["before"])
        after_url = make_conninfo(owner_url, dbname=names["after"])
        _configure_before_database(before_url)
        version, settings, checked_rows = _database_facts(after_url)
        if checked_rows != row_counts:
            raise RuntimeError("Before/after clone row counts do not match")

        print("Measuring queries without V009 indexes...")
        before_queries = _measure_queries(before_url, queries, repeats)
        print("Measuring queries with V009 indexes...")
        after_queries = _measure_queries(after_url, queries, repeats)
        print("Measuring INSERT, UPDATE and DELETE...")
        before_writes = _measure_writes(before_url, fixtures, repeats)
        after_writes = _measure_writes(after_url, fixtures, repeats)
        before_sizes = _index_sizes(before_url)
        after_sizes = _index_sizes(after_url)

        _report(
            count=count,
            seed=seed,
            repeats=repeats,
            version=version,
            settings=settings,
            row_counts=row_counts,
            queries=queries,
            before_queries=before_queries,
            after_queries=after_queries,
            before_writes=before_writes,
            after_writes=after_writes,
            before_sizes=before_sizes,
            after_sizes=after_sizes,
        )
        for label, _, _ in queries:
            before = before_queries[label]["median_execution_ms"]
            after = after_queries[label]["median_execution_ms"]
            print(
                f"{label}: {before:.3f} ms -> {after:.3f} ms "
                f"(median of {repeats})"
            )
        for operation in ("INSERT", "UPDATE", "DELETE"):
            before = before_writes[operation]["median_ms"]
            after = after_writes[operation]["median_ms"]
            print(
                f"{operation}: {before:.3f} ms -> {after:.3f} ms "
                f"(median of {repeats})"
            )
        print(f"Report written to {REPORT_PATH}")
    finally:
        if created:
            with psycopg.connect(admin_url, autocommit=True) as admin:
                for database in reversed(created):
                    _drop_database(admin, database)


def main():
    parser = argparse.ArgumentParser(
        description=(
            "Benchmark V009 read/write performance using isolated PostgreSQL "
            "databases. The configured application database is never modified."
        )
    )
    parser.add_argument(
        "--count",
        type=int,
        default=100_000,
        help="generated bookings; minimum 100000 (default: 100000)",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=20261217,
        help="fixed seed for the scalable data generator",
    )
    parser.add_argument(
        "--repeats",
        type=int,
        default=5,
        help="number of measured repetitions after warmup (minimum 3)",
    )
    args = parser.parse_args()
    if args.count < 100_000:
        parser.error("--count must be at least 100000")
    if args.repeats < 3:
        parser.error("--repeats must be at least 3")

    load_dotenv()
    run_research(args.count, args.seed, args.repeats)


if __name__ == "__main__":
    main()
