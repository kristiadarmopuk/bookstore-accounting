import math

import pandas as pd
from database import get_connection

LOW_STOCK_THRESHOLD = 5

MOVEMENT_LABELS = {
    "initial": "Початковий залишок",
    "supply": "Надходження (поставка)",
    "sale": "Продаж",
    "adjustment": "Коригування вручну",
}

STATUS_OUT = "🔴 Немає"
STATUS_LOW = "🟠 Закінчується"
STATUS_OK = "🟢 Достатньо"


def get_low_stock_count(threshold: int = LOW_STOCK_THRESHOLD) -> tuple[int, int]:
  """Повертає (скільки позицій закінчується разом з відсутніми, скільки відсутні)."""
  conn = get_connection()
  cur = conn.cursor()
  cur.execute(
      "SELECT COUNT(*), COALESCE(SUM(stock_quantity = 0), 0) FROM books"
      " WHERE stock_quantity <= ?",
      (threshold,),
  )
  low, out = cur.fetchone()
  conn.close()
  return int(low), int(out)


def get_stock_status_dataframe(
    threshold: int = LOW_STOCK_THRESHOLD, days: int = 30
) -> pd.DataFrame:

  conn = get_connection()
  df = pd.read_sql_query(
      """
        SELECT b.id AS "ID",
               b.title AS "Назва",
               TRIM(COALESCE(a.first_name, '') || ' ' || COALESCE(a.last_name, '')) AS "Автор",
               COALESCE(p.name, '') AS "Видавництво",
               COALESCE(b.genre, '') AS "Жанр",
               b.stock_quantity AS "Залишок",
               b.price AS "Ціна",
               b.cost_price AS "Собівартість",
               COALESCE(sold.qty, 0) AS "Продано за період"
        FROM books b
        LEFT JOIN authors a ON a.id = b.author_id
        LEFT JOIN publishers p ON p.id = b.publisher_id
        LEFT JOIN (
            SELECT si.book_id, SUM(si.quantity) AS qty
            FROM sale_items si
            JOIN sales s ON s.id = si.sale_id
            WHERE s.sale_date >= datetime('now', 'localtime', ?)
            GROUP BY si.book_id
        ) sold ON sold.book_id = b.id
        ORDER BY b.stock_quantity ASC, b.title
    """,
      conn,
      params=(f"-{int(days)} days",),
  )
  conn.close()

  if df.empty:
    return df

  def status(stock):
    if stock == 0:
      return STATUS_OUT
    return STATUS_LOW if stock <= threshold else STATUS_OK

  df["Статус"] = df["Залишок"].apply(status)
  df["Вистачить на (дн.)"] = df.apply(
      lambda r: round(r["Залишок"] / (r["Продано за період"] / days))
      if r["Продано за період"] > 0
      else None,
      axis=1,
  )
  df["Вартість залишку (грн)"] = (df["Залишок"] * df["Собівартість"]).round(2)

  def recommend(r):
    if r["Залишок"] > threshold:
      return 0
    target = max(math.ceil(r["Продано за період"]), threshold * 2)
    return int(target - r["Залишок"])

  df["Рекомендовано замовити"] = df.apply(recommend, axis=1)
  return df


def get_stock_movements_dataframe(
    book_id: int | None = None,
    movement_type: str | None = None,
    days: int | None = None,
) -> pd.DataFrame:
  """Журнал руху товару (заповнюється тригерами БД та ручним коригуванням)."""
  conditions, params = [], []
  if book_id is not None:
    conditions.append("m.book_id = ?")
    params.append(book_id)
  if movement_type:
    conditions.append("m.movement_type = ?")
    params.append(movement_type)
  if days:
    conditions.append("m.movement_date >= datetime('now', 'localtime', ?)")
    params.append(f"-{int(days)} days")
  where = ("WHERE " + " AND ".join(conditions)) if conditions else ""

  conn = get_connection()
  df = pd.read_sql_query(
      f"""
        SELECT m.id AS "№",
               m.movement_date AS "Дата",
               b.title AS "Книга",
               m.movement_type AS "Тип",
               m.quantity_change AS "Зміна (шт.)",
               m.note AS "Примітка"
        FROM stock_movements m
        JOIN books b ON b.id = m.book_id
        {where}
        ORDER BY m.id DESC
    """,
      conn,
      params=params,
  )
  conn.close()

  if df.empty:
    return df

  if book_id is not None and not movement_type and not days:
    df["Залишок після операції"] = df["Зміна (шт.)"][::-1].cumsum()[::-1]
  df["Тип"] = df["Тип"].map(MOVEMENT_LABELS).fillna(df["Тип"])
  return df


def get_import_log_dataframe() -> pd.DataFrame:
  """Журнал імпорту файлів (метадані ETL): хто, коли, що і з яким результатом."""
  conn = get_connection()
  df = pd.read_sql_query(
      """
        SELECT l.id AS "№",
               l.created_at AS "Дата",
               CASE l.source_type WHEN 'books' THEN 'Каталог книг'
                    ELSE 'Накладна поставки' END AS "Джерело",
               COALESCE(l.file_name, '-') AS "Файл",
               UPPER(COALESCE(l.file_format, '')) AS "Формат",
               l.rows_total AS "Рядків",
               l.rows_ok AS "Прийнято",
               l.rows_skipped AS "Пропущено",
               l.rows_error AS "З помилками",
               CASE l.status WHEN 'success' THEN '✅ Успішно'
                    ELSE '❌ Помилка' END AS "Статус",
               COALESCE(u.username, '-') AS "Користувач",
               l.supply_id AS "Поставка №",
               COALESCE(l.message, '') AS "Примітка"
        FROM import_log l
        LEFT JOIN users u ON u.id = l.user_id
        ORDER BY l.id DESC
    """,
      conn,
  )
  conn.close()
  df["Поставка №"] = df["Поставка №"].astype("Int64")
  return df