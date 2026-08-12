from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from datetime import date
from pathlib import Path

from .models import (
    CashAccount,
    EsppOffering,
    MonthlyIncome,
    OneOffExpense,
    Person,
    RecurringExpense,
    RsuVest,
    SavedScenario,
    StockAssumption,
    StockPrice,
)
from .tax import REST_OF_UK


class Database:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(self.path)
        self.connection.row_factory = sqlite3.Row
        self._create_schema()

    def close(self) -> None:
        self.connection.close()

    def _create_schema(self) -> None:
        self.connection.executescript(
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
        self._ensure_people_payroll_columns()
        self._ensure_people()
        self._ensure_cash_account()
        primary_id = self.primary_person().id
        assert primary_id is not None
        legacy_pot = self.connection.execute(
            "SELECT value FROM settings WHERE key = 'opening_espp_pot'"
        ).fetchone()
        if legacy_pot:
            self.connection.execute(
                "INSERT OR IGNORE INTO settings(key, value) VALUES (?, ?)",
                (f"opening_espp_pot_{primary_id}", legacy_pot["value"]),
            )
        self._ensure_income_table(primary_id)
        self._ensure_espp_table(primary_id)
        self._ensure_rsu_table(primary_id)
        self._ensure_expense_enabled_columns()
        self._ensure_stock_volatility_column()
        self._ensure_stock_market_columns()
        self.connection.execute(
            """INSERT OR IGNORE INTO stock_assumptions(
                   id, company_name, current_price, price_date, annual_appreciation
               ) VALUES (1, 'Company stock', 0, ?, 0)""",
            (date.today().isoformat(),),
        )
        self.connection.commit()

    def _ensure_expense_enabled_columns(self) -> None:
        for table in ("recurring_expenses", "one_off_expenses"):
            if "enabled" not in self._table_columns(table):
                self.connection.execute(
                    f"ALTER TABLE {table} ADD COLUMN enabled INTEGER NOT NULL DEFAULT 1"
                )

    def _ensure_stock_volatility_column(self) -> None:
        if "annual_volatility" not in self._table_columns("stock_assumptions"):
            self.connection.execute(
                """ALTER TABLE stock_assumptions
                   ADD COLUMN annual_volatility REAL NOT NULL DEFAULT 30"""
            )

    def _ensure_stock_market_columns(self) -> None:
        columns = self._table_columns("stock_assumptions")
        additions = {
            "ticker": "TEXT NOT NULL DEFAULT ''",
            "quote_currency": "TEXT NOT NULL DEFAULT 'GBP'",
            "native_price": "REAL NOT NULL DEFAULT 0",
            "fx_rate_to_gbp": "REAL NOT NULL DEFAULT 1",
            "history_years": "INTEGER NOT NULL DEFAULT 3",
        }
        for column, definition in additions.items():
            if column not in columns:
                self.connection.execute(
                    f"ALTER TABLE stock_assumptions ADD COLUMN {column} {definition}"
                )

    def _ensure_people_payroll_columns(self) -> None:
        columns = self._table_columns("people")
        if "tax_code" not in columns:
            self.connection.execute(
                "ALTER TABLE people ADD COLUMN tax_code TEXT NOT NULL DEFAULT '1257L'"
            )
        if "student_loan_plan" not in columns:
            self.connection.execute(
                """ALTER TABLE people ADD COLUMN student_loan_plan
                   TEXT NOT NULL DEFAULT 'None'"""
            )
        if "postgraduate_loan" not in columns:
            self.connection.execute(
                """ALTER TABLE people ADD COLUMN postgraduate_loan
                   INTEGER NOT NULL DEFAULT 0"""
            )

    def _ensure_cash_account(self) -> None:
        count = self.connection.execute("SELECT COUNT(*) FROM cash_accounts").fetchone()[0]
        if count == 0:
            self.connection.execute(
                "INSERT INTO cash_accounts(name, balance, enabled) VALUES (?, 0, 1)",
                ("Current and savings",),
            )

    def _ensure_people(self) -> None:
        count = self.connection.execute("SELECT COUNT(*) FROM people").fetchone()[0]
        if count == 0:
            region = self.get_setting("region", REST_OF_UK)
            pay_day = int(self.get_setting("pay_day", "28"))
            self.connection.execute(
                "INSERT INTO people(name, tax_region, pay_day, is_primary) VALUES (?, ?, ?, 1)",
                ("Me", region, pay_day),
            )
            self.connection.execute(
                "INSERT INTO people(name, tax_region, pay_day, is_primary) VALUES (?, ?, ?, 0)",
                ("Partner", region, pay_day),
            )
        elif count == 1:
            primary = self.connection.execute(
                "SELECT tax_region, pay_day FROM people ORDER BY is_primary DESC, id LIMIT 1"
            ).fetchone()
            self.connection.execute(
                "INSERT INTO people(name, tax_region, pay_day, is_primary) VALUES (?, ?, ?, 0)",
                ("Partner", primary["tax_region"], primary["pay_day"]),
            )
        self.connection.commit()

    def _table_columns(self, table: str) -> set[str]:
        return {
            str(row["name"])
            for row in self.connection.execute(f"PRAGMA table_info({table})").fetchall()
        }

    def _ensure_income_table(self, primary_id: int) -> None:
        columns = self._table_columns("monthly_income")
        if columns and "person_id" not in columns:
            self.connection.execute("ALTER TABLE monthly_income RENAME TO monthly_income_legacy")
            self._create_income_table()
            self.connection.execute(
                """INSERT INTO monthly_income(
                       id, person_id, month, annual_salary, additional_pay,
                       pension_percent, espp_percent, bik_monthly
                   )
                   SELECT id, ?, month, annual_salary, additional_pay,
                          pension_percent, espp_percent, bik_monthly
                   FROM monthly_income_legacy""",
                (primary_id,),
            )
            self.connection.execute("DROP TABLE monthly_income_legacy")
        elif not columns:
            self._create_income_table()

    def _create_income_table(self) -> None:
        self.connection.execute(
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

    def _ensure_espp_table(self, primary_id: int) -> None:
        columns = self._table_columns("espp_offerings")
        required = {"person_id", "offering_start_date", "purchase_date"}
        if columns and not required.issubset(columns):
            rows = self.connection.execute(
                "SELECT id, purchase_date FROM espp_offerings"
            ).fetchall()
            self.connection.execute("ALTER TABLE espp_offerings RENAME TO espp_offerings_legacy")
            self._create_espp_table()
            for row in rows:
                purchase = date.fromisoformat(row["purchase_date"])
                start = _offering_start_for_purchase(purchase)
                self.connection.execute(
                    """INSERT INTO espp_offerings(
                           id, person_id, offering_start_date, purchase_date
                       ) VALUES (?, ?, ?, ?)""",
                    (row["id"], primary_id, start.isoformat(), purchase.isoformat()),
                )
            self.connection.execute("DROP TABLE espp_offerings_legacy")
        elif not columns:
            self._create_espp_table()

    def _create_espp_table(self) -> None:
        self.connection.execute(
            """CREATE TABLE espp_offerings (
                   id INTEGER PRIMARY KEY,
                   person_id INTEGER NOT NULL REFERENCES people(id),
                   offering_start_date TEXT NOT NULL,
                   purchase_date TEXT NOT NULL,
                   UNIQUE(person_id, purchase_date)
               )"""
        )

    def _ensure_rsu_table(self, primary_id: int) -> None:
        columns = self._table_columns("rsu_vests")
        if columns and ("person_id" not in columns or "share_price" in columns):
            rows = self.connection.execute(
                "SELECT id, vest_date, shares, note FROM rsu_vests"
            ).fetchall()
            self.connection.execute("ALTER TABLE rsu_vests RENAME TO rsu_vests_legacy")
            self._create_rsu_table()
            for row in rows:
                self.connection.execute(
                    """INSERT INTO rsu_vests(id, person_id, vest_date, shares, note)
                       VALUES (?, ?, ?, ?, ?)""",
                    (row["id"], primary_id, row["vest_date"], row["shares"], row["note"]),
                )
            self.connection.execute("DROP TABLE rsu_vests_legacy")
        elif not columns:
            self._create_rsu_table()

    def _create_rsu_table(self) -> None:
        self.connection.execute(
            """CREATE TABLE rsu_vests (
                   id INTEGER PRIMARY KEY,
                   person_id INTEGER NOT NULL REFERENCES people(id),
                   vest_date TEXT NOT NULL,
                   shares REAL NOT NULL,
                   note TEXT NOT NULL DEFAULT ''
               )"""
        )

    def get_setting(self, key: str, default: str) -> str:
        row = self.connection.execute(
            "SELECT value FROM settings WHERE key = ?", (key,)
        ).fetchone()
        return str(row["value"]) if row else default

    def set_setting(self, key: str, value: str | int | float) -> None:
        self.connection.execute(
            """INSERT INTO settings(key, value) VALUES (?, ?)
               ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
            (key, str(value)),
        )
        self.connection.commit()

    def people(self) -> list[Person]:
        rows = self.connection.execute(
            "SELECT * FROM people ORDER BY is_primary DESC, id"
        ).fetchall()
        return [
            Person(
                id=row["id"],
                name=row["name"],
                tax_region=row["tax_region"],
                pay_day=row["pay_day"],
                is_primary=bool(row["is_primary"]),
                tax_code=row["tax_code"],
                student_loan_plan=row["student_loan_plan"],
                postgraduate_loan=bool(row["postgraduate_loan"]),
            )
            for row in rows
        ]

    def primary_person(self) -> Person:
        return self.people()[0]

    def save_person(self, person: Person) -> None:
        if person.id is None:
            raise ValueError("A saved person must have an id")
        self.connection.execute(
            """UPDATE people SET name = ?, tax_region = ?, pay_day = ?,
               is_primary = ?, tax_code = ?, student_loan_plan = ?,
               postgraduate_loan = ? WHERE id = ?""",
            (
                person.name,
                person.tax_region,
                person.pay_day,
                int(person.is_primary),
                person.tax_code,
                person.student_loan_plan,
                int(person.postgraduate_loan),
                person.id,
            ),
        )
        self.connection.commit()

    def cash_accounts(self) -> list[CashAccount]:
        rows = self.connection.execute(
            "SELECT * FROM cash_accounts ORDER BY id"
        ).fetchall()
        return [
            CashAccount(
                id=row["id"],
                name=row["name"],
                balance=row["balance"],
                enabled=bool(row["enabled"]),
            )
            for row in rows
        ]

    def save_cash_account(self, item: CashAccount) -> int:
        return self._insert_or_update(
            "cash_accounts",
            ("name", "balance", "enabled"),
            (item.name, item.balance, int(item.enabled)),
            item.id,
        )

    def opening_cash_balance(self) -> float:
        row = self.connection.execute(
            "SELECT COALESCE(SUM(balance), 0) FROM cash_accounts WHERE enabled = 1"
        ).fetchone()
        return float(row[0])

    def scenarios(self) -> list[SavedScenario]:
        rows = self.connection.execute(
            "SELECT * FROM saved_scenarios ORDER BY name COLLATE NOCASE"
        ).fetchall()
        return [
            SavedScenario(
                id=row["id"],
                name=row["name"],
                snapshot=row["snapshot"],
                created_at=row["created_at"],
            )
            for row in rows
        ]

    def scenario(self, scenario_id: int) -> SavedScenario | None:
        row = self.connection.execute(
            "SELECT * FROM saved_scenarios WHERE id = ?", (scenario_id,)
        ).fetchone()
        if not row:
            return None
        return SavedScenario(
            id=row["id"],
            name=row["name"],
            snapshot=row["snapshot"],
            created_at=row["created_at"],
        )

    def save_scenario(self, name: str, snapshot: str) -> int:
        self.connection.execute(
            """INSERT INTO saved_scenarios(name, snapshot) VALUES (?, ?)
               ON CONFLICT(name) DO UPDATE SET
                   snapshot = excluded.snapshot,
                   created_at = CURRENT_TIMESTAMP""",
            (name, snapshot),
        )
        self.connection.commit()
        row = self.connection.execute(
            "SELECT id FROM saved_scenarios WHERE name = ?", (name,)
        ).fetchone()
        return int(row["id"])

    def stock_assumption(self) -> StockAssumption:
        row = self.connection.execute(
            "SELECT * FROM stock_assumptions WHERE id = 1"
        ).fetchone()
        return StockAssumption(
            company_name=row["company_name"],
            current_price=row["current_price"],
            price_date=date.fromisoformat(row["price_date"]),
            annual_appreciation=row["annual_appreciation"],
            annual_volatility=row["annual_volatility"],
            ticker=row["ticker"],
            quote_currency=row["quote_currency"],
            native_price=row["native_price"],
            fx_rate_to_gbp=row["fx_rate_to_gbp"],
            history_years=row["history_years"],
        )

    def save_stock_assumption(self, item: StockAssumption) -> None:
        self.connection.execute(
            """UPDATE stock_assumptions SET company_name = ?, current_price = ?,
               price_date = ?, annual_appreciation = ?, annual_volatility = ?,
               ticker = ?, quote_currency = ?, native_price = ?,
               fx_rate_to_gbp = ?, history_years = ?
               WHERE id = 1""",
            (
                item.company_name,
                item.current_price,
                item.price_date.isoformat(),
                item.annual_appreciation,
                item.annual_volatility,
                item.ticker,
                item.quote_currency,
                item.native_price,
                item.fx_rate_to_gbp,
                item.history_years,
            ),
        )
        self.connection.commit()

    def replace_stock_price_history(
        self, ticker: str, prices: Iterable[StockPrice]
    ) -> None:
        self.connection.execute(
            "DELETE FROM stock_price_history WHERE ticker = ?", (ticker,)
        )
        self.connection.executemany(
            """INSERT INTO stock_price_history(
                   ticker, price_date, native_close, gbp_close, fx_rate_to_gbp
               ) VALUES (?, ?, ?, ?, ?)""",
            (
                (
                    price.ticker,
                    price.price_date.isoformat(),
                    price.native_close,
                    price.gbp_close,
                    price.fx_rate_to_gbp,
                )
                for price in prices
            ),
        )
        self.connection.commit()

    def stock_price_history(self, ticker: str) -> list[StockPrice]:
        rows = self.connection.execute(
            """SELECT * FROM stock_price_history
               WHERE ticker = ? ORDER BY price_date""",
            (ticker,),
        ).fetchall()
        return [
            StockPrice(
                ticker=row["ticker"],
                price_date=date.fromisoformat(row["price_date"]),
                native_close=row["native_close"],
                gbp_close=row["gbp_close"],
                fx_rate_to_gbp=row["fx_rate_to_gbp"],
            )
            for row in rows
        ]

    def save_monthly_income(self, item: MonthlyIncome) -> int:
        person_id = item.person_id or self.primary_person().id
        values = (
            person_id,
            item.month.replace(day=1).isoformat(),
            item.annual_salary,
            item.additional_pay,
            item.pension_percent,
            item.espp_percent,
            item.bik_monthly,
        )
        if item.id is None:
            self.connection.execute(
                """INSERT INTO monthly_income(
                       person_id, month, annual_salary, additional_pay,
                       pension_percent, espp_percent, bik_monthly
                   ) VALUES (?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(person_id, month) DO UPDATE SET
                       annual_salary = excluded.annual_salary,
                       additional_pay = excluded.additional_pay,
                       pension_percent = excluded.pension_percent,
                       espp_percent = excluded.espp_percent,
                       bik_monthly = excluded.bik_monthly""",
                values,
            )
        else:
            self.connection.execute(
                """UPDATE monthly_income SET person_id = ?, month = ?,
                   annual_salary = ?, additional_pay = ?, pension_percent = ?,
                   espp_percent = ?, bik_monthly = ? WHERE id = ?""",
                (*values, item.id),
            )
        self.connection.commit()
        row = self.connection.execute(
            "SELECT id FROM monthly_income WHERE person_id = ? AND month = ?",
            values[:2],
        ).fetchone()
        return int(row["id"])

    def monthly_incomes(self) -> list[MonthlyIncome]:
        rows = self.connection.execute(
            "SELECT * FROM monthly_income ORDER BY month, person_id"
        ).fetchall()
        return [
            MonthlyIncome(
                id=row["id"],
                month=date.fromisoformat(row["month"]),
                annual_salary=row["annual_salary"],
                additional_pay=row["additional_pay"],
                pension_percent=row["pension_percent"],
                espp_percent=row["espp_percent"],
                bik_monthly=row["bik_monthly"],
                person_id=row["person_id"],
            )
            for row in rows
        ]

    def save_espp_offering(self, item: EsppOffering) -> int:
        values = (
            item.person_id,
            item.offering_start_date.isoformat(),
            item.purchase_date.isoformat(),
        )
        if item.id is None:
            self.connection.execute(
                """INSERT INTO espp_offerings(
                       person_id, offering_start_date, purchase_date
                   ) VALUES (?, ?, ?)
                   ON CONFLICT(person_id, purchase_date) DO UPDATE SET
                       offering_start_date = excluded.offering_start_date""",
                values,
            )
        else:
            self.connection.execute(
                """UPDATE espp_offerings SET person_id = ?, offering_start_date = ?,
                   purchase_date = ? WHERE id = ?""",
                (*values, item.id),
            )
        self.connection.commit()
        row = self.connection.execute(
            "SELECT id FROM espp_offerings WHERE person_id = ? AND purchase_date = ?",
            (item.person_id, item.purchase_date.isoformat()),
        ).fetchone()
        return int(row["id"])

    def espp_offerings(self) -> list[EsppOffering]:
        rows = self.connection.execute(
            "SELECT * FROM espp_offerings ORDER BY purchase_date, person_id"
        ).fetchall()
        return [
            EsppOffering(
                id=row["id"],
                person_id=row["person_id"],
                offering_start_date=date.fromisoformat(row["offering_start_date"]),
                purchase_date=date.fromisoformat(row["purchase_date"]),
            )
            for row in rows
        ]

    def save_rsu_vest(self, item: RsuVest) -> int:
        values = (item.person_id, item.vest_date.isoformat(), item.shares, item.note)
        return self._insert_or_update(
            "rsu_vests",
            ("person_id", "vest_date", "shares", "note"),
            values,
            item.id,
        )

    def rsu_vests(self) -> list[RsuVest]:
        rows = self.connection.execute(
            "SELECT * FROM rsu_vests ORDER BY vest_date, person_id"
        ).fetchall()
        return [
            RsuVest(
                id=row["id"],
                person_id=row["person_id"],
                vest_date=date.fromisoformat(row["vest_date"]),
                shares=row["shares"],
                note=row["note"],
            )
            for row in rows
        ]

    def save_recurring_expense(self, item: RecurringExpense) -> int:
        values = (
            item.name,
            item.category,
            item.amount,
            item.frequency_months,
            item.next_due.isoformat(),
            int(item.enabled),
        )
        return self._insert_or_update(
            "recurring_expenses",
            ("name", "category", "amount", "frequency_months", "next_due", "enabled"),
            values,
            item.id,
        )

    def recurring_expenses(self) -> list[RecurringExpense]:
        rows = self.connection.execute(
            "SELECT * FROM recurring_expenses ORDER BY category, name"
        ).fetchall()
        return [
            RecurringExpense(
                id=row["id"],
                name=row["name"],
                category=row["category"],
                amount=row["amount"],
                frequency_months=row["frequency_months"],
                next_due=date.fromisoformat(row["next_due"]),
                enabled=bool(row["enabled"]),
            )
            for row in rows
        ]

    def save_one_off_expense(self, item: OneOffExpense) -> int:
        values = (
            item.name,
            item.category,
            item.amount,
            item.due_date.isoformat(),
            int(item.enabled),
        )
        return self._insert_or_update(
            "one_off_expenses",
            ("name", "category", "amount", "due_date", "enabled"),
            values,
            item.id,
        )

    def one_off_expenses(self) -> list[OneOffExpense]:
        rows = self.connection.execute(
            "SELECT * FROM one_off_expenses ORDER BY due_date"
        ).fetchall()
        return [
            OneOffExpense(
                id=row["id"],
                name=row["name"],
                category=row["category"],
                amount=row["amount"],
                due_date=date.fromisoformat(row["due_date"]),
                enabled=bool(row["enabled"]),
            )
            for row in rows
        ]

    def _insert_or_update(
        self,
        table: str,
        columns: tuple[str, ...],
        values: tuple[object, ...],
        item_id: int | None,
    ) -> int:
        if item_id is None:
            placeholders = ", ".join("?" for _ in values)
            cursor = self.connection.execute(
                f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({placeholders})",
                values,
            )
            result = int(cursor.lastrowid)
        else:
            assignments = ", ".join(f"{column} = ?" for column in columns)
            self.connection.execute(
                f"UPDATE {table} SET {assignments} WHERE id = ?", (*values, item_id)
            )
            result = item_id
        self.connection.commit()
        return result

    def delete(self, table: str, item_id: int) -> None:
        allowed = {
            "monthly_income",
            "espp_offerings",
            "rsu_vests",
            "recurring_expenses",
            "one_off_expenses",
            "cash_accounts",
            "saved_scenarios",
        }
        if table not in allowed:
            raise ValueError(f"Unknown table: {table}")
        self.connection.execute(f"DELETE FROM {table} WHERE id = ?", (item_id,))
        self.connection.commit()

    def delete_many(self, table: str, item_ids: Iterable[int]) -> None:
        for item_id in item_ids:
            self.delete(table, item_id)


def _add_months(value: date, months: int) -> date:
    import calendar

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
