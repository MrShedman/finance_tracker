from datetime import date
import sqlite3

from finance_tracker.database import Database
from finance_tracker.models import (
    CashAccount,
    MonthlyIncome,
    OneOffExpense,
    StockAssumption,
    StockPrice,
)


def test_database_round_trip_and_month_upsert(tmp_path):
    database = Database(tmp_path / "tracker.db")
    database.save_monthly_income(MonthlyIncome(None, date(2026, 8, 1), 60_000))
    database.save_monthly_income(MonthlyIncome(None, date(2026, 8, 1), 65_000))
    partner_id = database.people()[1].id
    database.save_monthly_income(
        MonthlyIncome(None, date(2026, 8, 1), 40_000, person_id=partner_id)
    )
    partner = database.people()[1]
    partner.tax_code = "K11"
    partner.student_loan_plan = "Plan 2"
    partner.postgraduate_loan = True
    database.save_person(partner)
    saved_partner = database.people()[1]
    assert saved_partner.tax_code == "K11"
    assert saved_partner.student_loan_plan == "Plan 2"
    assert saved_partner.postgraduate_loan is True
    rows = database.monthly_incomes()
    assert len(rows) == 2
    assert {row.annual_salary for row in rows} == {65_000, 40_000}

    item_id = database.save_one_off_expense(
        OneOffExpense(None, "Car", "Transport", 20_000, date(2027, 2, 1))
    )
    assert database.one_off_expenses()[0].id == item_id
    payment = database.one_off_expenses()[0]
    payment.enabled = False
    database.save_one_off_expense(payment)
    assert database.one_off_expenses()[0].enabled is False
    database.delete("one_off_expenses", item_id)
    assert database.one_off_expenses() == []

    database.save_stock_assumption(
        StockAssumption(
            "ACME",
            91.38,
            date(2026, 8, 1),
            7.5,
            28.0,
            ticker="ACME",
            quote_currency="USD",
            native_price=123.45,
            fx_rate_to_gbp=0.74,
            history_years=3,
        )
    )
    stock = database.stock_assumption()
    assert stock.company_name == "ACME"
    assert stock.annual_volatility == 28.0
    assert stock.ticker == "ACME"
    assert stock.quote_currency == "USD"
    assert stock.native_price == 123.45
    database.replace_stock_price_history(
        "ACME",
        [StockPrice("ACME", date(2026, 8, 1), 123.45, 91.38, 0.74)],
    )
    cached = database.stock_price_history("ACME")
    assert cached[0].gbp_close == 91.38

    account = database.cash_accounts()[0]
    account.balance = 5_000
    database.save_cash_account(account)
    database.save_cash_account(CashAccount(None, "Savings", 7_500, False))
    assert database.opening_cash_balance() == 5_000

    scenario_id = database.save_scenario("Baseline", '{"version":1}')
    database.save_scenario("Baseline", '{"version":2}')
    assert database.scenario(scenario_id).snapshot == '{"version":2}'
    database.close()


def test_legacy_database_is_migrated_without_losing_rows(tmp_path):
    path = tmp_path / "legacy.db"
    connection = sqlite3.connect(path)
    connection.executescript(
        """
        CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        INSERT INTO settings VALUES ('pay_day', '26');
        INSERT INTO settings VALUES ('opening_espp_pot', '750');
        CREATE TABLE people (
            id INTEGER PRIMARY KEY, name TEXT, tax_region TEXT,
            pay_day INTEGER, is_primary INTEGER
        );
        INSERT INTO people VALUES (1, 'Legacy user', 'England, Wales & Northern Ireland', 26, 1);
        CREATE TABLE stock_assumptions (
            id INTEGER PRIMARY KEY, company_name TEXT, current_price REAL,
            price_date TEXT, annual_appreciation REAL
        );
        INSERT INTO stock_assumptions VALUES (1, 'Legacy Co', 90, '2026-07-01', 6);
        CREATE TABLE monthly_income (
            id INTEGER PRIMARY KEY, month TEXT UNIQUE, annual_salary REAL,
            additional_pay REAL, pension_percent REAL, espp_percent REAL,
            bik_monthly REAL
        );
        INSERT INTO monthly_income VALUES (1, '2026-08-01', 80000, 0, 5, 10, 100);
        CREATE TABLE espp_offerings (
            id INTEGER PRIMARY KEY, purchase_date TEXT UNIQUE,
            start_price REAL, end_price REAL
        );
        INSERT INTO espp_offerings VALUES (1, '2027-01-31', 100, 120);
        CREATE TABLE rsu_vests (
            id INTEGER PRIMARY KEY, vest_date TEXT, shares REAL,
            share_price REAL, note TEXT
        );
        INSERT INTO rsu_vests VALUES (1, '2026-11-15', 45, 120, 'Tranche');
        """
    )
    connection.close()

    database = Database(path)
    people = database.people()
    assert len(people) == 2
    assert people[0].pay_day == 26
    assert people[0].tax_code == "1257L"
    assert people[0].student_loan_plan == "None"
    assert people[0].postgraduate_loan is False
    assert database.cash_accounts()[0].name == "Current and savings"
    assert database.monthly_incomes()[0].person_id == people[0].id
    assert database.espp_offerings()[0].offering_start_date == date(2026, 8, 1)
    assert database.rsu_vests()[0].shares == 45
    assert database.get_setting(f"opening_espp_pot_{people[0].id}", "0") == "750"
    stock = database.stock_assumption()
    assert stock.company_name == "Legacy Co"
    assert stock.annual_volatility == 30.0
    assert stock.ticker == ""
    assert stock.quote_currency == "GBP"
    database.close()
