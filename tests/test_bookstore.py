import datetime
import sqlite3
from concurrent.futures import ThreadPoolExecutor
import pandas as pd
import pytest
from database import get_connection
from models import User
from pathlib import Path


def q(sql, params=()):
  conn = get_connection()
  try:
    return conn.execute(sql, params).fetchall()
  finally:
    conn.close()


def stock(book_id):
  return q("SELECT stock_quantity FROM books WHERE id=?", (book_id,))[0][0]


def check_invariant():
  """Залишок кожної книги = сума змін у журналі руху."""
  bad = q("""
      SELECT b.id FROM books b
      WHERE b.stock_quantity <> (SELECT COALESCE(SUM(quantity_change), 0)
                                 FROM stock_movements WHERE book_id = b.id)
  """)
  assert bad == []


class FakeUpload:
  def __init__(self, name, data: bytes):
    self.name, self._data = name, data

  def getvalue(self):
    return self._data


# Бізнес-логіка
def test_sale_with_discount(db):
  from modules.sales_logic import process_sale

  ok, _ = process_sale([{"book_id": 1, "quantity": 2}], 2, 3, "Картка")
  assert ok
  total = q("SELECT total_amount, discount_percent FROM sales")[0]
  assert total == (450.0, 10) 
  assert stock(1) == 13
  assert q("SELECT quantity_change FROM stock_movements WHERE movement_type='sale'")[0][0] == -2
  check_invariant()


def test_sale_insufficient_stock_rolls_back(db):
  from modules.sales_logic import process_sale

  ok, _ = process_sale([{"book_id": 4, "quantity": 99}], 2, None, "Готівка")
  assert not ok
  assert q("SELECT COUNT(*) FROM sales")[0][0] == 0
  assert stock(4) == 5


def test_sale_empty_cart(db):
  from modules.sales_logic import process_sale

  assert process_sale([], 2, None, "Готівка")[0] is False


def test_supply_updates_stock_and_cost(db):
  from modules.supplies_logic import process_supply

  ok, _ = process_supply(1, 1, [{"book_id": 4, "quantity": 10, "purchase_price": 300.0}])
  assert ok
  assert stock(4) == 15
  assert q("SELECT cost_price FROM books WHERE id=4")[0][0] == 300.0
  check_invariant()


def test_supply_import_creates_book_and_author(db):
  from modules.supplies_logic import prepare_supply_import, process_supply_import

  raw = pd.DataFrame([{"title": "Інтернат", "author": "Сергій Жадан",
                       "quantity": 20, "purchase_price": 200}])
  prepared, err = prepare_supply_import(raw, 1)
  assert err == "" and prepared.loc[0, "status"] == "new"
  ok, _ = process_supply_import(prepared, 1, 1, "t.csv", "csv")
  assert ok
  assert q("SELECT stock_quantity FROM books WHERE title='Інтернат'")[0][0] == 20
  assert q("SELECT COUNT(*) FROM authors WHERE last_name='Жадан'")[0][0] == 1
  assert q("SELECT status FROM import_log")[0][0] == "success"
  check_invariant()


def test_supply_import_rejects_bad_row(db):
  from modules.supplies_logic import prepare_supply_import, process_supply_import

  raw = pd.DataFrame([{"title": "X Y", "author": "Іван Франко",
                       "quantity": -1, "purchase_price": 100}])
  prepared, _ = prepare_supply_import(raw, 1)
  assert prepared.loc[0, "status"] == "error"
  assert process_supply_import(prepared, 1, 1)[0] is False
  assert q("SELECT COUNT(*) FROM supplies")[0][0] == 0


def test_books_import_detects_duplicate(db):
  from modules.files_logic import prepare_books_import

  raw = pd.DataFrame([{"title": "Кобзар", "author": "Тарас Шевченко",
                       "publisher": "А-ба-ба-га-ла-ма-га", "price": 250}])
  prepared, _ = prepare_books_import(raw)
  assert prepared.loc[0, "status"] == "duplicate"


def test_xml_with_doctype_rejected(db):
  from modules.files_logic import read_table_file

  xml = b'<?xml version="1.0"?><!DOCTYPE a [<!ENTITY x "y">]><a><r><t>1</t></r></a>'
  with pytest.raises(ValueError):
    read_table_file(FakeUpload("bad.xml", xml))


def test_authentication(db):
  from modules.auth_logic import authenticate_user

  assert authenticate_user("admin", "admin123").role == "admin"
  assert authenticate_user("admin", "wrong") is None


def test_kpis_match_manual_calculation(db):
  from modules.analytics_logic import compute_kpis, get_sales_detail
  from modules.sales_logic import process_sale

  process_sale([{"book_id": 1, "quantity": 2}], 2, 3, "Картка")
  today = datetime.date.today()
  kpi = compute_kpis(get_sales_detail(today, today))
  assert kpi["revenue"] == 450.0 and kpi["checks"] == 1 and kpi["items_sold"] == 2
  assert kpi["profit"] == pytest.approx(450.0 - 2 * 155.0)


# Тригери 
def test_trigger_negative_price(db):
  conn = get_connection()
  with pytest.raises(sqlite3.IntegrityError):
    conn.execute("INSERT INTO books (title, price, stock_quantity) VALUES ('X', -1, 0)")
  conn.close()


def test_trigger_protect_delete(db):
  from modules.sales_logic import process_sale

  process_sale([{"book_id": 1, "quantity": 1}], 2, None, "Готівка")
  conn = get_connection()
  with pytest.raises(sqlite3.IntegrityError):
    conn.execute("DELETE FROM books WHERE id=1")
  conn.close()


def test_trigger_stock_check(db):
  conn = get_connection()
  conn.execute("INSERT INTO sales (user_id, payment_type) VALUES (2, 'Готівка')")
  with pytest.raises(sqlite3.IntegrityError):
    conn.execute("INSERT INTO sale_items (sale_id, book_id, quantity, price) VALUES (1, 4, 99, 490)")
  conn.close()


def test_trigger_supply_validation(db):
  conn = get_connection()
  conn.execute("INSERT INTO supplies (publisher_id, user_id, total_amount) VALUES (1, 1, 0)")
  with pytest.raises(sqlite3.IntegrityError):
    conn.execute("INSERT INTO supply_items (supply_id, book_id, quantity, purchase_price) VALUES (1, 1, 0, 10)")
  conn.close()


def test_invariant_after_mixed_operations(db):
  from modules.inventory_logic import update_book
  from modules.sales_logic import process_sale
  from modules.supplies_logic import process_supply

  process_sale([{"book_id": 1, "quantity": 3}, {"book_id": 2, "quantity": 1}], 2, None, "Готівка")
  process_supply(1, 1, [{"book_id": 1, "quantity": 5, "purchase_price": 100.0}])
  update_book(6, "1984", 5, 4, "Антиутопія", 290.0, 20, 2021) 
  check_invariant()

def test_trigger_logs_initial_stock(db):
  conn = get_connection()
  conn.execute(
      "INSERT INTO books (title, price, stock_quantity, cost_price)"
      " VALUES ('Тест', 100, 7, 60)"
  )
  conn.commit()
  conn.close()
  rows = q(
      "SELECT movement_type, quantity_change FROM stock_movements"
      " WHERE book_id = (SELECT id FROM books WHERE title = 'Тест')"
  )
  assert rows == [("initial", 7)]
  check_invariant()


# Ролі
@pytest.mark.parametrize("role,expected", [("admin", 8), ("cashier", 4), ("analyst", 4)])
def test_menu_by_role(db, role, expected):
  from streamlit.testing.v1 import AppTest

  at = AppTest.from_file(str(Path(__file__).resolve().parent.parent / "app.py"), default_timeout=30)
  at.session_state["user"] = User(id=1, username="t", role=role)
  at.run()
  assert not at.exception
  assert len(at.sidebar.radio[0].options) == expected


def test_cashier_sees_only_own_receipts(db):
  from modules.sales_logic import get_sales_list_dataframe, process_sale

  process_sale([{"book_id": 1, "quantity": 1}], 1, None, "Готівка") 
  process_sale([{"book_id": 2, "quantity": 1}], 2, None, "Готівка") 
  today = datetime.date.today()
  assert len(get_sales_list_dataframe(today, today)) == 2
  assert len(get_sales_list_dataframe(today, today, only_user_id=2)) == 1


# Паралельний доступ
def test_concurrent_purchase_of_last_copies(db):
  from modules.sales_logic import process_sale

  with ThreadPoolExecutor(8) as ex:
    res = list(ex.map(lambda _: process_sale(
        [{"book_id": 4, "quantity": 1}], 2, None, "Готівка"), range(8)))
  successes = sum(ok for ok, _ in res)
  print("успішних:", successes, "повідомлення:", [m for ok, m in res if not ok][:3])
  assert stock(4) >= 0
  assert successes == 5 - stock(4) 
  assert not any("locked" in m for ok, m in res if not ok)
  check_invariant()


def test_trigger_negative_price_on_update(db):
  conn = get_connection()
  with pytest.raises(sqlite3.IntegrityError):
    conn.execute("UPDATE books SET price = -5 WHERE id = 1")
  conn.close()