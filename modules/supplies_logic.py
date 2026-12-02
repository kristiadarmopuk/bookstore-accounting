import datetime

import pandas as pd
from database import get_connection
from modules.files_logic import (
    _clean_str,
    _to_float,
    _to_int,
    dataframe_to_csv_bytes,
    log_import,
    log_import_failure,
)


def get_supplies_dataframe():
  """Отримує історію всіх поставок з інформацією про видавництво та користувача."""
  conn = get_connection()
  query = """
        SELECT 
            s.id AS "ID",
            p.name AS "Видавництво",
            u.username AS "Прийняв (Користувач)",
            s.supply_date AS "Дата поставки",
            s.total_amount AS "Загальна сума (грн)"
        FROM supplies s
        LEFT JOIN publishers p ON s.publisher_id = p.id
        LEFT JOIN users u ON s.user_id = u.id
        ORDER BY s.id DESC
    """
  df = pd.read_sql_query(query, conn)
  conn.close()
  return df


def get_supply_items_dataframe(supply_id: int):
  """Отримує деталі конкретної поставки за її ID."""
  conn = get_connection()
  query = """
        SELECT 
            b.title AS "Книга",
            si.quantity AS "Кількість",
            si.purchase_price AS "Закупівельна ціна (грн)",
            (si.quantity * si.purchase_price) as "Сума (грн)"
        FROM supply_items si
        LEFT JOIN books b ON si.book_id = b.id
        WHERE si.supply_id = ?
    """
  df = pd.read_sql_query(query, conn, params=(supply_id,))
  conn.close()
  return df


def process_supply(
    publisher_id: int, user_id: int, items: list[dict]
) -> tuple[bool, str]:
  """Атомарно проводить поставку товарів для вже створених у базі книг."""
  if not items:
    return False, "Поставка не містить жодної позиції!"

  conn = get_connection()
  cursor = conn.cursor()

  try:
    cursor.execute("BEGIN IMMEDIATE;")

    total_amount = sum(
        item["quantity"] * item["purchase_price"] for item in items
    )

    cursor.execute(
        """
            INSERT INTO supplies (publisher_id, user_id, total_amount)
            VALUES (?, ?, ?)
        """,
        (publisher_id, user_id, total_amount),
    )
    supply_id = cursor.lastrowid

    for item in items:
      qty = item["quantity"]
      p_price = item["purchase_price"]
      book_id = item["book_id"]

      if qty <= 0 or p_price < 0:
        raise ValueError("Кількість та ціна мають бути додатними числами!")

      cursor.execute(
          """
                INSERT INTO supply_items (supply_id, book_id, quantity, purchase_price)
                VALUES (?, ?, ?, ?)
            """,
          (supply_id, book_id, qty, p_price),
      )

    conn.commit()
    conn.close()
    return (
        True,
        f"Поставку №{supply_id} успішно проведено! Прийнято позицій: {len(items)}.",
    )

  except Exception as e:
    cursor.execute("ROLLBACK;")
    conn.close()
    return False, f"Помилка проведення поставки: {str(e)}"


def register_book_for_supply(
    title: str,
    publisher_id: int,
    genre: str,
    sell_price: float,
    year: int,
    author_id: int | None = None,
    new_author: dict | None = None,
) -> tuple[bool, str, int | None]:
  """Створює (за потреби) автора й нову книгу з нульовим залишком в одній транзакції."""
  conn = get_connection()
  cur = conn.cursor()
  try:
    cur.execute("BEGIN IMMEDIATE")
    if new_author:
      cur.execute(
          "INSERT INTO authors (first_name, last_name, country)"
          " VALUES (?, ?, ?)",
          (
              new_author["first_name"].strip(),
              new_author["last_name"].strip(),
              new_author.get("country", "").strip(),
          ),
      )
      author_id = cur.lastrowid
    cur.execute(
        """
        INSERT INTO books (title, author_id, publisher_id, genre, price,
                           stock_quantity, year, cost_price)
        VALUES (?, ?, ?, ?, ?, 0, ?, 0)
        """,
        (title.strip(), author_id, publisher_id, genre.strip(),
         float(sell_price), int(year)),
    )
    book_id = cur.lastrowid
    conn.commit()
    return True, "", book_id
  except Exception as e:
    conn.rollback()
    return False, str(e), None
  finally:
    conn.close()

# ІМПОРТ НАКЛАДНОЇ З ФАЙЛУ (CSV / JSON / XML)
_SUPPLY_ALIASES = {
    "title": "title",
    "назва": "title",
    "назва книги": "title",
    "книга": "title",
    "author": "author",
    "автор": "author",
    "quantity": "quantity",
    "qty": "quantity",
    "кількість": "quantity",
    "к-сть": "quantity",
    "purchase_price": "purchase_price",
    "закупівельна ціна": "purchase_price",
    "закупівельна ціна (грн)": "purchase_price",
    "ціна закупівлі": "purchase_price",
    "ціна": "purchase_price",
    "price": "purchase_price",
    "sell_price": "sell_price",
    "ціна продажу": "sell_price",
    "роздрібна ціна": "sell_price",
    "genre": "genre",
    "жанр": "genre",
    "year": "year",
    "рік": "year",
}

# Така сама орієнтовна частка собівартості в ціні, як при імпорті каталогу
COST_SHARE = 0.62


def supply_import_template_csv() -> bytes:
  """Приклад файлу накладної (шаблон для завантаження)."""
  example = pd.DataFrame([
      {
          "title": "Інтернат",
          "author": "Сергій Жадан",
          "quantity": 20,
          "purchase_price": 200,
      },
      {
          "title": "Солодка Даруся",
          "author": "Марія Матіос",
          "quantity": 10,
          "purchase_price": 175,
      },
  ])
  return dataframe_to_csv_bytes(example)


def _norm(value) -> str:
  """Нормалізація для порівняння: зайві пробіли прибрано, нижній регістр."""
  return " ".join(_clean_str(value).split()).lower()


def prepare_supply_import(
    raw_df: pd.DataFrame, publisher_id: int
) -> tuple[pd.DataFrame | None, str]:
  """Перевіряє файл накладної й визначає, що з кожним рядком робити."""
  df = raw_df.copy()
  df.columns = [
      _SUPPLY_ALIASES.get(str(c).strip().lower(), str(c).strip().lower())
      for c in df.columns
  ]

  missing = [
      c for c in ("title", "quantity", "purchase_price") if c not in df.columns
  ]
  if missing:
    return None, (
        "У файлі відсутні обов'язкові стовпці: "
        + ", ".join(missing)
        + ". Потрібні: title (назва), quantity (кількість),"
        " purchase_price (закупівельна ціна)."
    )

  conn = get_connection()
  cur = conn.cursor()
  cur.execute("SELECT TRIM(first_name || ' ' || last_name) FROM authors")
  known_authors = {_norm(r[0]) for r in cur.fetchall()}
  cur.execute(
      """
        SELECT b.id, b.title,
               TRIM(COALESCE(a.first_name, '') || ' ' || COALESCE(a.last_name, ''))
        FROM books b
        LEFT JOIN authors a ON a.id = b.author_id
        WHERE b.publisher_id = ?
    """,
      (publisher_id,),
  )
  known_books = {(_norm(r[1]), _norm(r[2])): r[0] for r in cur.fetchall()}
  conn.close()

  current_year = datetime.date.today().year
  rows = []
  for pos, (_, r) in enumerate(df.iterrows(), start=1):
    errors = []

    title = " ".join(_clean_str(r.get("title")).split())
    if not title:
      errors.append("порожня назва")

    qty = _to_int(r.get("quantity"))
    if qty is None or qty <= 0:
      errors.append("кількість має бути цілим числом більше 0")

    purchase = _to_float(r.get("purchase_price"))
    if purchase is None or purchase < 0:
      errors.append("некоректна закупівельна ціна")

    author = (
        " ".join(_clean_str(r.get("author")).split())
        if "author" in df.columns
        else ""
    )
    genre = _clean_str(r.get("genre")) if "genre" in df.columns else ""

    year = None
    if "year" in df.columns and _clean_str(r.get("year")):
      year = _to_int(r.get("year"))
      if year is None or not (1000 <= year <= current_year + 1):
        errors.append("некоректний рік")

    sell_price = None
    if "sell_price" in df.columns and _clean_str(r.get("sell_price")):
      sell_price = _to_float(r.get("sell_price"))
      if sell_price is None or sell_price < 0:
        errors.append("некоректна ціна продажу")

    book_id = known_books.get((_norm(title), _norm(author)))
    new_author = False
    if errors:
      status, message = "error", "; ".join(errors)
    elif book_id is not None:
      status, message = "existing", "Книга є в базі - додається до накладної"
    else:
      status = "new"
      if not author:
        status, message = "error", "для нової книги вкажіть автора"
      elif _norm(author) not in known_authors and len(author.split()) < 2:
        status, message = "error", "для нового автора вкажіть ім'я та прізвище"
      else:
        new_author = _norm(author) not in known_authors
        message = "Нова книга" + (" і новий автор" if new_author else "")
        message += " - доповніть жанр і рік"
        if sell_price is None and purchase is not None:
          sell_price = round(purchase / COST_SHARE, 2)
          message += "; ціну продажу розраховано автоматично (можна змінити)"

    rows.append({
        "line": pos,
        "title": title,
        "author": author,
        "quantity": qty,
        "purchase_price": purchase,
        "genre": genre,
        "year": year,
        "sell_price": sell_price if status == "new" else None,
        "book_id": book_id,
        "new_author": new_author and status == "new",
        "status": status,
        "message": message,
    })

  return pd.DataFrame(rows), ""


def process_supply_import(
    prepared: pd.DataFrame,
    publisher_id: int,
    user_id: int,
    file_name: str = "",
    file_format: str = "",
) -> tuple[bool, str]:
  """Проводить накладну з файлу ОДНІЄЮ транзакцією."""
  if prepared is None or prepared.empty:
    return False, "Накладна порожня!"
  if (prepared["status"] == "error").any():
    return False, "У файлі є помилкові рядки - виправте їх і завантажте знову."

  conn = get_connection()
  cur = conn.cursor()
  try:
    cur.execute("BEGIN IMMEDIATE")

    cur.execute("SELECT id, TRIM(first_name || ' ' || last_name) FROM authors")
    authors = {_norm(name): aid for aid, name in cur.fetchall()}
    created_books: dict[tuple[str, str], int] = {}
    new_authors = new_books = 0
    items = []

    for _, r in prepared.iterrows():
      qty = int(r["quantity"])
      price = float(r["purchase_price"])

      if r["status"] == "existing":
        book_id = int(r["book_id"])
      else:
        key = (_norm(r["title"]), _norm(r["author"]))
        if key in created_books: 
          book_id = created_books[key]
        else:
          akey = _norm(r["author"])
          if akey not in authors:
            parts = r["author"].split()
            cur.execute(
                "INSERT INTO authors (first_name, last_name, country)"
                " VALUES (?, ?, ?)",
                (" ".join(parts[:-1]), parts[-1], ""),
            )
            authors[akey] = cur.lastrowid
            new_authors += 1

          sell = r["sell_price"]
          if pd.isna(sell) or float(sell) < 0:
            raise ValueError(
                f"Для нової книги «{r['title']}» вкажіть ціну продажу."
            )
          year = None if pd.isna(r["year"]) else int(r["year"])
          if year is not None and not (
              1000 <= year <= datetime.date.today().year + 1
          ):
            raise ValueError(f"Некоректний рік для книги «{r['title']}».")
          cur.execute(
              """
                INSERT INTO books (title, author_id, publisher_id, genre,
                                   price, stock_quantity, year, cost_price)
                VALUES (?, ?, ?, ?, ?, 0, ?, ?)
            """,
              (
                  r["title"],
                  authors[akey],
                  publisher_id,
                  _clean_str(r["genre"]) or "Не вказано",
                  float(sell),
                  year,
                  price,
              ),
          )
          book_id = cur.lastrowid
          created_books[key] = book_id
          new_books += 1

      items.append((book_id, qty, price))

    total = sum(q * p for _, q, p in items)
    cur.execute(
        "INSERT INTO supplies (publisher_id, user_id, total_amount)"
        " VALUES (?, ?, ?)",
        (publisher_id, user_id, total),
    )
    supply_id = cur.lastrowid
    for book_id, qty, price in items:
      cur.execute(
          "INSERT INTO supply_items (supply_id, book_id, quantity,"
          " purchase_price) VALUES (?, ?, ?, ?)",
          (supply_id, book_id, qty, price),
      )

    total_txt = f"{total:,.2f}".replace(",", " ")
    msg = (
        f"Поставку №{supply_id} проведено! Позицій: {len(items)}, на суму"
        f" {total_txt} грн."
    )
    if new_books:
      msg += f" Створено нових книг: {new_books}."
    if new_authors:
      msg += f" Нових авторів: {new_authors}."
    log_import(
        conn,
        "supply",
        file_name,
        file_format,
        rows_total=len(prepared),
        rows_ok=len(items),
        rows_skipped=0,
        rows_error=0,
        status="success",
        message=msg,
        user_id=user_id,
        supply_id=supply_id,
    )
    conn.commit()
    return True, msg
  except Exception as e:
    conn.rollback()
    log_import_failure(
        "supply", file_name, file_format, len(prepared), str(e), user_id
    )
    return False, f"Помилка імпорту накладної (жодних змін не збережено): {e}"
  finally:
    conn.close()