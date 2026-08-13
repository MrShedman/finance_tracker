from __future__ import annotations

import calendar
import sqlite3
from datetime import date

from .tax import REST_OF_UK


def initialise_database(connection: sqlite3.Connection) -> None:
    """Create current tables and upgrade databases from earlier app versions."""
    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS people (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            tax_region TEXT NOT NULL,
            pay_day INTEGER NOT NULL DEFAULT 28,
            is_primary INTEGER NOT NULL DEFAULT 0,
            tax_code TEXT NOT NULL DEFAULT '1257L',
            student_loan_plan TEXT NOT NULL DEFAULT 'None',
            postgraduate_loan INTEGER NOT NULL DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS cash_accounts (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            balance REAL NOT NULL DEFAULT 0,
            enabled INTEGER NOT NULL DEFAULT 1
        );

        CREATE TABLE IF NOT EXISTS saved_scenarios (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL UNIQUE,
            snapshot TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS stock_assumptions (
            id INTEGER PRIMARY KEY CHECK(id = 1),
            company_name TEXT NOT NULL,
            current_price REAL NOT NULL DEFAULT 0,
            price_date TEXT NOT NULL,
            annual_appreciation REAL NOT NULL DEFAULT 0,
            annual_volatility REAL NOT NULL DEFAULT 30,
            ticker TEXT NOT NULL DEFAULT '',
            quote_currency TEXT NOT NULL DEFAULT 'GBP',
            native_price REAL NOT NULL DEFAULT 0,
            fx_rate_to_gbp REAL NOT NULL DEFAULT 1,
            history_years INTEGER NOT NULL DEFAULT 3
        );

        CREATE TABLE IF NOT EXISTS stock_price_history (
            ticker TEXT NOT NULL,
            price_date TEXT NOT NULL,
            native_close REAL NOT NULL,
            gbp_close REAL NOT NULL,
            fx_rate_to_gbp REAL NOT NULL,
            PRIMARY KEY(ticker, price_date)
        );

        CREATE TABLE IF NOT EXISTS recurring_expenses (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            category TEXT NOT NULL,
            amount REAL NOT NULL,
            frequency_months INTEGER NOT NULL DEFAULT 1,
            next_due TEXT NOT NULL,
            enabled INTEGER NOT NULL DEFAULT 1
        );

        CREATE TABLE IF NOT EXISTS one_off_expenses (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            category TEXT NOT NULL,
            amount REAL NOT NULL,
            due_date TEXT NOT NULL,
            enabled INTEGER NOT NULL DEFAULT 1
        );
        """
    )
    _ensure_people_payroll_columns(connection)
    _ensure_people(connection)
    _ensure_cash_account(connection)
    primary_id = _primary_person_id(connection)
    _migrate_opening_espp_pot(connection, primary_id)
    _ensure_income_table(connection, primary_id)
    _ensure_espp_table(connection, primary_id)
    _ensure_rsu_table(connection, primary_id)
    _ensure_expense_enabled_columns(connection)
    _ensure_stock_columns(connection)
    connection.execute(
        """INSERT OR IGNORE INTO stock_assumptions(
               id, company_name, current_price, price_date, annual_appreciation
           ) VALUES (1, 'Company stock', 0, ?, 0)""",
        (date.today().isoformat(),),
    )
    connection.commit()


def _table_columns(connection: sqlite3.Connection, table: str) -> set[str]:
    return {
        str(row["name"])
        for row in connection.execute(f"PRAGMA table_info({table})").fetchall()
    }


def _setting(connection: sqlite3.Connection, key: str, default: str) -> str:
    row = connection.execute(
        "SELECT value FROM settings WHERE key = ?", (key,)
    ).fetchone()
    return str(row["value"]) if row else default


def _ensure_people_payroll_columns(connection: sqlite3.Connection) -> None:
    columns = _table_columns(connection, "people")
    additions = {
        "tax_code": "TEXT NOT NULL DEFAULT '1257L'",
        "student_loan_plan": "TEXT NOT NULL DEFAULT 'None'",
        "postgraduate_loan": "INTEGER NOT NULL DEFAULT 0",
    }
    for column, definition in additions.items():
        if column not in columns:
            connection.execute(
                f"ALTER TABLE people ADD COLUMN {column} {definition}"
            )


def _ensure_people(connection: sqlite3.Connection) -> None:
    count = connection.execute("SELECT COUNT(*) FROM people").fetchone()[0]
    if count == 0:
        region = _setting(connection, "region", REST_OF_UK)
        pay_day = int(_setting(connection, "pay_day", "28"))
        connection.execute(
            """INSERT INTO people(name, tax_region, pay_day, is_primary)
               VALUES (?, ?, ?, 1)""",
            ("Me", region, pay_day),
        )
        connection.execute(
            """INSERT INTO people(name, tax_region, pay_day, is_primary)
               VALUES (?, ?, ?, 0)""",
            ("Partner", region, pay_day),
        )
    elif count == 1:
        primary = connection.execute(
            """SELECT tax_region, pay_day FROM people
               ORDER BY is_primary DESC, id LIMIT 1"""
        ).fetchone()
        connection.execute(
            """INSERT INTO people(name, tax_region, pay_day, is_primary)
               VALUES (?, ?, ?, 0)""",
            ("Partner", primary["tax_region"], primary["pay_day"]),
        )
    connection.commit()


def _ensure_cash_account(connection: sqlite3.Connection) -> None:
    count = connection.execute("SELECT COUNT(*) FROM cash_accounts").fetchone()[0]
    if count == 0:
        connection.execute(
            "INSERT INTO cash_accounts(name, balance, enabled) VALUES (?, 0, 1)",
            ("Current and savings",),
        )


def _primary_person_id(connection: sqlite3.Connection) -> int:
    row = connection.execute(
        "SELECT id FROM people ORDER BY is_primary DESC, id LIMIT 1"
    ).fetchone()
    return int(row["id"])


def _migrate_opening_espp_pot(
    connection: sqlite3.Connection, primary_id: int
) -> None:
    legacy = connection.execute(
        "SELECT value FROM settings WHERE key = 'opening_espp_pot'"
    ).fetchone()
    if legacy:
        connection.execute(
            "INSERT OR IGNORE INTO settings(key, value) VALUES (?, ?)",
            (f"opening_espp_pot_{primary_id}", legacy["value"]),
        )


def _ensure_expense_enabled_columns(connection: sqlite3.Connection) -> None:
    for table in ("recurring_expenses", "one_off_expenses"):
        if "enabled" not in _table_columns(connection, table):
            connection.execute(
                f"ALTER TABLE {table} ADD COLUMN enabled INTEGER NOT NULL DEFAULT 1"
            )


def _ensure_stock_columns(connection: sqlite3.Connection) -> None:
    columns = _table_columns(connection, "stock_assumptions")
    additions = {
        "annual_volatility": "REAL NOT NULL DEFAULT 30",
        "ticker": "TEXT NOT NULL DEFAULT ''",
        "quote_currency": "TEXT NOT NULL DEFAULT 'GBP'",
        "native_price": "REAL NOT NULL DEFAULT 0",
        "fx_rate_to_gbp": "REAL NOT NULL DEFAULT 1",
        "history_years": "INTEGER NOT NULL DEFAULT 3",
    }
    for column, definition in additions.items():
        if column not in columns:
            connection.execute(
                f"ALTER TABLE stock_assumptions ADD COLUMN {column} {definition}"
            )


def _ensure_income_table(
    connection: sqlite3.Connection, primary_id: int
) -> None:
    columns = _table_columns(connection, "monthly_income")
    if columns and "person_id" not in columns:
        connection.execute(
            "ALTER TABLE monthly_income RENAME TO monthly_income_legacy"
        )
        _create_income_table(connection)
        connection.execute(
            """INSERT INTO monthly_income(
                   id, person_id, month, annual_salary, additional_pay,
                   pension_percent, espp_percent, bik_monthly
               )
               SELECT id, ?, month, annual_salary, additional_pay,
                      pension_percent, espp_percent, bik_monthly
               FROM monthly_income_legacy""",
            (primary_id,),
        )
        connection.execute("DROP TABLE monthly_income_legacy")
    elif not columns:
        _create_income_table(connection)


def _create_income_table(connection: sqlite3.Connection) -> None:
    connection.execute(
        """CREATE TABLE monthly_income (
               id INTEGER PRIMARY KEY,
               person_id INTEGER NOT NULL REFERENCES people(id),
               month TEXT NOT NULL,
               annual_salary REAL NOT NULL,
               additional_pay REAL NOT NULL DEFAULT 0,
               pension_percent REAL NOT NULL DEFAULT 0,
               espp_percent REAL NOT NULL DEFAULT 0,
               bik_monthly REAL NOT NULL DEFAULT 0,
               UNIQUE(person_id, month)
           )"""
    )


def _ensure_espp_table(
    connection: sqlite3.Connection, primary_id: int
) -> None:
    columns = _table_columns(connection, "espp_offerings")
    required = {"person_id", "offering_start_date", "purchase_date"}
    if columns and not required.issubset(columns):
        rows = connection.execute(
            "SELECT id, purchase_date FROM espp_offerings"
        ).fetchall()
        connection.execute(
            "ALTER TABLE espp_offerings RENAME TO espp_offerings_legacy"
        )
        _create_espp_table(connection)
        for row in rows:
            purchase = date.fromisoformat(row["purchase_date"])
            connection.execute(
                """INSERT INTO espp_offerings(
                       id, person_id, offering_start_date, purchase_date
                   ) VALUES (?, ?, ?, ?)""",
                (
                    row["id"],
                    primary_id,
                    _offering_start_for_purchase(purchase).isoformat(),
                    purchase.isoformat(),
                ),
            )
        connection.execute("DROP TABLE espp_offerings_legacy")
    elif not columns:
        _create_espp_table(connection)


def _create_espp_table(connection: sqlite3.Connection) -> None:
    connection.execute(
        """CREATE TABLE espp_offerings (
               id INTEGER PRIMARY KEY,
               person_id INTEGER NOT NULL REFERENCES people(id),
               offering_start_date TEXT NOT NULL,
               purchase_date TEXT NOT NULL,
               UNIQUE(person_id, purchase_date)
           )"""
    )


def _ensure_rsu_table(connection: sqlite3.Connection, primary_id: int) -> None:
    columns = _table_columns(connection, "rsu_vests")
    if columns and ("person_id" not in columns or "share_price" in columns):
        rows = connection.execute(
            "SELECT id, vest_date, shares, note FROM rsu_vests"
        ).fetchall()
        connection.execute("ALTER TABLE rsu_vests RENAME TO rsu_vests_legacy")
        _create_rsu_table(connection)
        for row in rows:
            connection.execute(
                """INSERT INTO rsu_vests(id, person_id, vest_date, shares, note)
                   VALUES (?, ?, ?, ?, ?)""",
                (
                    row["id"],
                    primary_id,
                    row["vest_date"],
                    row["shares"],
                    row["note"],
                ),
            )
        connection.execute("DROP TABLE rsu_vests_legacy")
    elif not columns:
        _create_rsu_table(connection)


def _create_rsu_table(connection: sqlite3.Connection) -> None:
    connection.execute(
        """CREATE TABLE rsu_vests (
               id INTEGER PRIMARY KEY,
               person_id INTEGER NOT NULL REFERENCES people(id),
               vest_date TEXT NOT NULL,
               shares REAL NOT NULL,
               note TEXT NOT NULL DEFAULT ''
           )"""
    )


def _add_months(value: date, months: int) -> date:
    index = value.year * 12 + value.month - 1 + months
    year, zero_month = divmod(index, 12)
    month = zero_month + 1
    day = min(value.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def _offering_start_for_purchase(purchase: date) -> date:
    if purchase.month == 1:
        return date(purchase.year - 1, 8, 1)
    if purchase.month == 7:
        return date(purchase.year, 2, 1)
    return _add_months(purchase, -6)
