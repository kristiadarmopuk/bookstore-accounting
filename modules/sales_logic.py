import datetime

import pandas as pd
from database import get_connection
from models import Customer


def get_customer_by_phone(phone: str) -> Customer | None:
  """Шукає клієнта за номером телефону. Повертає Customer або None."""
  conn = get_connection()
  cursor = conn.cursor()
  cursor.execute(
      "SELECT id, full_name, phone, discount_percent FROM customers WHERE phone"
      " = ?",
      (phone,),
  )
  row = cursor.fetchone()
  conn.close()
  if row:
    return Customer(
        id=row[0],
        full_name=row[1],
        phone=row[2],
        discount_percent=row[3] or 0,
    )
  return None


def add_customer(
    full_name: str, phone: str, discount_percent: int = 0
) -> tuple[bool, str, int | None]:
  """Реєструє нового клієнта. Знижка обмежена до 5% задля безпеки підприємства."""
  if not full_name.strip() or not phone.strip():
    return False, "Заповніть усі поля клієнта!", None

  if discount_percent > 5:
    discount_percent = 5

  try:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(
        "INSERT INTO customers (full_name, phone, discount_percent) VALUES (?,"
        " ?, ?)",
        (full_name.strip(), phone.strip(), discount_percent),
    )
    conn.commit()
    new_id = cursor.lastrowid
    conn.close()
    return True, f"Клієнта «{full_name}» успішно зареєстровано!", new_id
  except Exception as e:
    return (
        False,
        f"Помилка створення клієнта (можливо, телефон вже існує): {str(e)}",
        None,
    )


def process_sale(
    cart_items: list,
    user_id: int,
    customer_id: int | None,
    payment_type: str,
) -> tuple[bool, str]:

  if not cart_items:
    return False, "Кошик порожній!"

  conn = get_connection()
  cursor = conn.cursor()
  try:
    cursor.execute("BEGIN IMMEDIATE")

    discount = 0
    if customer_id:
      cursor.execute(
          "SELECT discount_percent FROM customers WHERE id = ?", (customer_id,)
      )
      res = cursor.fetchone()
      if res:
        discount = res[0] or 0
    factor = 1 - discount / 100


    lines = []
    for item in cart_items:
      cursor.execute(
          "SELECT title, price, cost_price, stock_quantity FROM books"
          " WHERE id = ?",
          (item["book_id"],),
      )
      book = cursor.fetchone()
      if not book:
        raise ValueError(f"Товар з ID {item['book_id']} не знайдено!")
      title, price, cost_price, stock = book
      qty = int(item["quantity"])
      if stock < qty:
        raise ValueError(
            f"Недостатньо товару «{title}» на складі! Доступно: {stock} шт."
        )
      lines.append((item["book_id"], qty, price, cost_price))

    subtotal = sum(q * p for _, q, p, _ in lines)
    total = round(subtotal * factor, 2)

    cursor.execute(
        """
            INSERT INTO sales (user_id, customer_id, payment_type,
                               discount_percent, subtotal, total_amount)
            VALUES (?, ?, ?, ?, ?, ?)
        """,
        (user_id, customer_id, payment_type, discount, round(subtotal, 2), total),
    )
    sale_id = cursor.lastrowid

    for book_id, qty, price, cost_price in lines:
      cursor.execute(
          """
                INSERT INTO sale_items (sale_id, book_id, quantity, price,
                                        cost_price, line_total)
                VALUES (?, ?, ?, ?, ?, ?)
            """,
          (sale_id, book_id, qty, price, cost_price, round(qty * price * factor, 2)),
      )

    conn.commit()
    return True, f"Продаж успішно оформлено! Чек №{sale_id} на суму {total:.2f} грн."
  except Exception as e:
    conn.rollback()
    return False, f"Помилка проведення продажу: {str(e)}"
  finally:
    conn.close()

# ПЕРЕГЛЯД ЧЕКІВ (лише читання)
def get_sales_date_bounds(
    only_user_id: int | None = None,
) -> tuple[datetime.date | None, datetime.date | None]:
  """Перша й остання дата чеків (для значень фільтра за замовчуванням)."""
  query = "SELECT MIN(DATE(sale_date)), MAX(DATE(sale_date)) FROM sales"
  params: tuple = ()
  if only_user_id is not None:
    query += " WHERE user_id = ?"
    params = (only_user_id,)
  conn = get_connection()
  cur = conn.cursor()
  cur.execute(query, params)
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
  """Список чеків за період. only_user_id - показати лише чеки цього касира."""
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
  """Позиції одного чека. Для касира додатково перевіряється, що чек його."""
  query = """
        SELECT b.title AS "Книга",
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