import datetime

import pandas as pd
from database import get_connection


def get_customer_by_phone(phone: str) -> dict | None:
  """Шукає клієнта за номером телефону. Повертає словник або None."""
  conn = get_connection()
  cur = conn.cursor()
  cur.execute(
      "SELECT id, full_name, phone, discount_percent FROM customers"
      " WHERE phone = ?",
      (phone.strip(),),
  )
  row = cur.fetchone()
  conn.close()
  if not row:
    return None
  return {
      "id": row[0],
      "full_name": row[1],
      "phone": row[2],
      "discount_percent": int(row[3] or 0),
  }


def add_customer(
    full_name: str, phone: str, discount_percent: int = 0
) -> tuple[bool, str, int | None]:
  """Швидка реєстрація клієнта програми лояльності."""
  full_name = (full_name or "").strip()
  phone = (phone or "").strip()
  if not full_name:
    return False, "Вкажіть ПІБ клієнта!", None
  if not phone:
    return False, "Вкажіть телефон клієнта!", None
  if not 0 <= int(discount_percent) <= 100:
    return False, "Некоректний відсоток знижки!", None

  conn = get_connection()
  try:
    cur = conn.cursor()
    cur.execute("SELECT 1 FROM customers WHERE phone = ?", (phone,))
    if cur.fetchone():
      return False, f"Клієнт із телефоном {phone} вже існує!", None
    cur.execute(
        "INSERT INTO customers (full_name, phone, discount_percent)"
        " VALUES (?, ?, ?)",
        (full_name, phone, int(discount_percent)),
    )
    conn.commit()
    return True, f"Клієнта «{full_name}» зареєстровано!", cur.lastrowid
  except Exception as e:
    conn.rollback()
    return False, f"Помилка бази даних: {e}", None
  finally:
    conn.close()


def process_sale(
    cart_items: list[dict],
    user_id: int,
    customer_id: int | None,
    payment_type: str,
) -> tuple[bool, str]:
  """Оформлює чек ОДНІЄЮ транзакцією.

  Залишок списує тригер БД (trg_sale_items_after_insert), він же пише
  журнал руху й перевіряє наявність товару.
  """
  if not cart_items:
    return False, "Кошик порожній!"

  conn = get_connection()
  cur = conn.cursor()
  try:
    cur.execute("BEGIN IMMEDIATE")

    discount = 0
    if customer_id is not None:
      cur.execute(
          "SELECT discount_percent FROM customers WHERE id = ?",
          (customer_id,),
      )
      row = cur.fetchone()
      if row:
        discount = int(row[0] or 0)
      else:
        customer_id = None
    factor = 1 - discount / 100

    lines = []
    subtotal = 0.0
    total = 0.0
    for item in cart_items:
      qty = int(item["quantity"])
      if qty <= 0:
        raise ValueError("Кількість має бути більшою за 0!")
      cur.execute(
          "SELECT title, price, cost_price FROM books WHERE id = ?",
          (int(item["book_id"]),),
      )
      book = cur.fetchone()
      if not book:
        raise ValueError(f"Книгу з ID {item['book_id']} не знайдено!")
      title, price, cost = book[0], float(book[1]), float(book[2] or 0)
      line_sum = price * qty
      line_total = round(line_sum * factor, 2)
      subtotal += line_sum
      total += line_total
      lines.append((int(item["book_id"]), qty, price, cost, line_total))

    cur.execute(
        """
        INSERT INTO sales (user_id, customer_id, payment_type,
                           discount_percent, subtotal, total_amount)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            user_id,
            customer_id,
            payment_type,
            discount,
            round(subtotal, 2),
            round(total, 2),
        ),
    )
    sale_id = cur.lastrowid

    for book_id, qty, price, cost, line_total in lines:
      cur.execute(
          """
          INSERT INTO sale_items (sale_id, book_id, quantity, price,
                                  cost_price, line_total)
          VALUES (?, ?, ?, ?, ?, ?)
          """,
          (sale_id, book_id, qty, price, cost, line_total),
      )

    conn.commit()
    return True, f"Продаж оформлено! Чек №{sale_id} на суму {total:.2f} грн."
  except Exception as e:
    conn.rollback()
    return False, f"Помилка оформлення продажу: {e}"
  finally:
    conn.close()


def get_sales_date_bounds(
    only_user_id: int | None = None,
) -> tuple[datetime.date | None, datetime.date | None]:
  """Перша й остання дата чеків (для значень фільтра за замовчуванням)."""
  conn = get_connection()
  cur = conn.cursor()
  if only_user_id is None:
    cur.execute("SELECT MIN(DATE(sale_date)), MAX(DATE(sale_date)) FROM sales")
  else:
    cur.execute(
        "SELECT MIN(DATE(sale_date)), MAX(DATE(sale_date)) FROM sales"
        " WHERE user_id = ?",
        (only_user_id,),
    )
  first, last = cur.fetchone()
  conn.close()
  if not first:
    return None, None
  return (
      datetime.date.fromisoformat(first),
      datetime.date.fromisoformat(last),
  )


def get_sales_list_dataframe(
    start_date: datetime.date,
    end_date: datetime.date,
    only_user_id: int | None = None,
    payment_type: str | None = None,
) -> pd.DataFrame:
  """Список чеків за період (включно з обома датами)."""
  conditions = ["DATE(s.sale_date) BETWEEN ? AND ?"]
  params: list = [start_date.isoformat(), end_date.isoformat()]
  if only_user_id is not None:
    conditions.append("s.user_id = ?")
    params.append(only_user_id)
  if payment_type:
    conditions.append("s.payment_type = ?")
    params.append(payment_type)

  conn = get_connection()
  df = pd.read_sql_query(
      f"""
        SELECT s.id AS "Чек №",
               s.sale_date AS "Дата",
               COALESCE(u.username, '-') AS "Касир",
               COALESCE(c.full_name, '-') AS "Клієнт",
               s.payment_type AS "Оплата",
               s.discount_percent AS "Знижка (%)",
               s.subtotal AS "Сума без знижки (грн)",
               s.total_amount AS "До сплати (грн)"
        FROM sales s
        LEFT JOIN users u ON u.id = s.user_id
        LEFT JOIN customers c ON c.id = s.customer_id
        WHERE {" AND ".join(conditions)}
        ORDER BY s.id DESC
    """,
      conn,
      params=params,
  )
  conn.close()
  return df


def get_sale_items_dataframe(
    sale_id: int, only_user_id: int | None = None
) -> pd.DataFrame:
  """Позиції одного чека. Для касира - лише якщо чек його власний."""
  query = """
        SELECT COALESCE(b.title, '(книгу видалено)') AS "Книга",
               si.quantity AS "Кількість",
               si.price AS "Ціна (грн)",
               si.line_total AS "Сума зі знижкою (грн)"
        FROM sale_items si
        JOIN sales s ON s.id = si.sale_id
        LEFT JOIN books b ON b.id = si.book_id
        WHERE si.sale_id = ?
  """
  params: list = [sale_id]
  if only_user_id is not None:
    query += " AND s.user_id = ?"
    params.append(only_user_id)
  query += " ORDER BY si.id"

  conn = get_connection()
  df = pd.read_sql_query(query, conn, params=params)
  conn.close()
  return df