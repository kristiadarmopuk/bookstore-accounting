import datetime
import io
import json
import re
import xml.etree.ElementTree as ET

import pandas as pd
from database import get_connection

BOOK_COLUMNS = [
    "title",
    "author",
    "publisher",
    "genre",
    "price",
    "cost_price",
    "stock_quantity",
    "year",
]

# Допустимі назви стовпців при імпорті (англійські, українські, старий формат)
_COLUMN_ALIASES = {
    "title": "title",
    "назва": "title",
    "назва книги": "title",
    "книга": "title",
    "author": "author",
    "автор": "author",
    "publisher": "publisher",
    "видавництво": "publisher",
    "genre": "genre",
    "жанр": "genre",
    "price": "price",
    "ціна": "price",
    "ціна (грн)": "price",
    "cost_price": "cost_price",
    "собівартість": "cost_price",
    "stock_quantity": "stock_quantity",
    "stock": "stock_quantity",
    "залишок": "stock_quantity",
    "кількість": "stock_quantity",
    "year": "year",
    "рік": "year",
    "author_id": "author_id",
    "publisher_id": "publisher_id",
}

# ЕКСПОРТ (DataFrame -> bytes)
def dataframe_to_csv_bytes(df: pd.DataFrame) -> bytes:
  """CSV з роздільником «;» та BOM - коректно відкривається в Excel."""
  return df.to_csv(index=False, sep=";").encode("utf-8-sig")


def dataframe_to_json_bytes(df: pd.DataFrame) -> bytes:
  """JSON: список об'єктів (кожен рядок таблиці = один об'єкт)."""
  return df.to_json(
      orient="records", force_ascii=False, indent=2, date_format="iso"
  ).encode("utf-8")


def _safe_tag(name) -> str:
  """Перетворює назву стовпця на коректне ім'я XML-елемента."""
  tag = re.sub(r"\W+", "_", str(name), flags=re.UNICODE).strip("_")
  if not tag or tag[0].isdigit():
    tag = f"f_{tag}"
  return tag


def dataframe_to_xml_bytes(
    df: pd.DataFrame, root_name: str = "data", row_name: str = "row"
) -> bytes:
  root = ET.Element(_safe_tag(root_name))
  tags = [_safe_tag(c) for c in df.columns]
  for _, row in df.iterrows():
    item = ET.SubElement(root, _safe_tag(row_name))
    for tag, value in zip(tags, row.tolist()):
      el = ET.SubElement(item, tag)
      el.text = "" if pd.isna(value) else str(value)
  ET.indent(root)
  return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def get_books_export_dataframe() -> pd.DataFrame:
  """Каталог книг у форматі, придатному для повторного імпорту."""
  conn = get_connection()
  df = pd.read_sql_query(
      """
        SELECT b.title AS title,
               TRIM(COALESCE(a.first_name, '') || ' ' || COALESCE(a.last_name, '')) AS author,
               COALESCE(p.name, '') AS publisher,
               COALESCE(b.genre, '') AS genre,
               b.price AS price,
               b.cost_price AS cost_price,
               b.stock_quantity AS stock_quantity,
               b.year AS year
        FROM books b
        LEFT JOIN authors a ON a.id = b.author_id
        LEFT JOIN publishers p ON p.id = b.publisher_id
        ORDER BY b.id
    """,
      conn,
  )
  conn.close()
  return df[BOOK_COLUMNS]


def books_import_template_csv() -> bytes:
  """Приклад файлу для імпорту (шаблон)."""
  example = pd.DataFrame(
      [
          {
              "title": "Інтернат",
              "author": "Сергій Жадан",
              "publisher": "Віват",
              "genre": "Роман",
              "price": 320,
              "cost_price": 200,
              "stock_quantity": 12,
              "year": 2017,
          },
          {
              "title": "Солодка Даруся",
              "author": "Марія Матіос",
              "publisher": "Видавництво Старого Лева",
              "genre": "Роман",
              "price": 280,
              "cost_price": 175,
              "stock_quantity": 8,
              "year": 2020,
          },
      ]
  )
  return dataframe_to_csv_bytes(example)

# ІМПОРТ (файл -> DataFrame)
def read_table_file(uploaded_file) -> pd.DataFrame:
  """Зчитує CSV, JSON або XML у таблицю. Формат визначається за розширенням."""
  name = getattr(uploaded_file, "name", "").lower()
  raw = uploaded_file.getvalue()

  if name.endswith(".json"):
    data = json.loads(raw.decode("utf-8-sig"))
    if isinstance(data, dict):
      # допускаємо {"books": [...]}
      lists = [v for v in data.values() if isinstance(v, list)]
      data = lists[0] if lists else [data]
    return pd.DataFrame(data)

  if name.endswith(".xml"):
    if b"<!DOCTYPE" in raw or b"<!ENTITY" in raw:
      raise ValueError("XML з DOCTYPE/ENTITY не підтримується з міркувань безпеки.")
    root = ET.fromstring(raw)
    records = []
    for item in list(root):
      rec = {child.tag: (child.text or "").strip() for child in item}
      if not rec and item.attrib:
        rec = dict(item.attrib)
      records.append(rec)
    return pd.DataFrame(records)

  try:
    text = raw.decode("utf-8-sig")
  except UnicodeDecodeError:
    text = raw.decode("cp1251")
  return pd.read_csv(io.StringIO(text), sep=None, engine="python")


def file_format_of(uploaded_file) -> str:
  """Формат файлу за розширенням (так само, як у read_table_file)."""
  name = getattr(uploaded_file, "name", "").lower()
  for ext in ("json", "xml"):
    if name.endswith("." + ext):
      return ext
  return "csv"


def log_import(
    conn,
    source_type: str,
    file_name: str,
    file_format: str,
    rows_total: int,
    rows_ok: int,
    rows_skipped: int,
    rows_error: int,
    status: str,
    message: str,
    user_id: int | None = None,
    supply_id: int | None = None,
) -> None:
  conn.execute(
      """
        INSERT INTO import_log (source_type, file_name, file_format,
                                rows_total, rows_ok, rows_skipped, rows_error,
                                status, message, user_id, supply_id)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """,
      (
          source_type,
          file_name or None,
          file_format or None,
          int(rows_total),
          int(rows_ok),
          int(rows_skipped),
          int(rows_error),
          status,
          message,
          user_id,
          supply_id,
      ),
  )


def log_import_failure(
    source_type: str,
    file_name: str,
    file_format: str,
    rows_total: int,
    message: str,
    user_id: int | None = None,
) -> None:
  try:
    conn = get_connection()
    try:
      log_import(
          conn, source_type, file_name, file_format, rows_total, 0, 0,
          rows_total, "failed", message[:500], user_id,
      )
      conn.commit()
    finally:
      conn.close()
  except Exception:
    pass


def _clean_str(value) -> str:
  if value is None or (not isinstance(value, str) and pd.isna(value)):
    return ""
  return str(value).strip()


def _to_float(value):
  s = _clean_str(value).replace(",", ".").replace(" ", "")
  if s == "":
    return None
  try:
    return float(s)
  except ValueError:
    return None


def _to_int(value):
  number = _to_float(value)
  if number is None or number != int(number):
    return None
  return int(number)


def prepare_books_import(raw_df: pd.DataFrame) -> tuple[pd.DataFrame | None, str]:
  df = raw_df.copy()
  df.columns = [_COLUMN_ALIASES.get(str(c).strip().lower(), str(c).strip().lower()) for c in df.columns]

  missing = [c for c in ("title", "price") if c not in df.columns]
  if missing:
    return None, (
        "У файлі відсутні обов'язкові стовпці: " + ", ".join(missing) +
        ". Потрібні щонайменше: title (назва) та price (ціна)."
    )

  conn = get_connection()
  cur = conn.cursor()
  cur.execute("SELECT id, TRIM(first_name || ' ' || last_name) FROM authors")
  author_by_id = {r[0]: r[1] for r in cur.fetchall()}
  author_names = {n.lower() for n in author_by_id.values()}
  cur.execute("SELECT id, name FROM publishers")
  pub_by_id = {r[0]: r[1] for r in cur.fetchall()}
  cur.execute(
      """
        SELECT b.title,
               TRIM(COALESCE(a.first_name, '') || ' ' || COALESCE(a.last_name, '')),
               COALESCE(p.name, '')
        FROM books b
        LEFT JOIN authors a ON a.id = b.author_id
        LEFT JOIN publishers p ON p.id = b.publisher_id
    """
  )

  seen = {tuple(v.lower() for v in r) for r in cur.fetchall()}
  conn.close()

  current_year = datetime.date.today().year
  rows = []
  for pos, (_, r) in enumerate(df.iterrows(), start=1):
    errors = []
    title = _clean_str(r.get("title"))
    if not title:
      errors.append("порожня назва")

    price = _to_float(r.get("price"))
    if price is None or price < 0:
      errors.append("некоректна ціна")

    cost = _to_float(r.get("cost_price")) if "cost_price" in df.columns else None
    if "cost_price" in df.columns and _clean_str(r.get("cost_price")) and (cost is None or cost < 0):
      errors.append("некоректна собівартість")
    if cost is None and price is not None:
      cost = round(price * 0.62, 2) 

    stock = 0
    if "stock_quantity" in df.columns and _clean_str(r.get("stock_quantity")):
      stock = _to_int(r.get("stock_quantity"))
      if stock is None or stock < 0:
        errors.append("некоректний залишок")

    year = None
    if "year" in df.columns and _clean_str(r.get("year")):
      year = _to_int(r.get("year"))
      if year is None or not (1000 <= year <= current_year + 1):
        errors.append("некоректний рік")

    author = _clean_str(r.get("author")) if "author" in df.columns else ""
    if not author and "author_id" in df.columns and _clean_str(r.get("author_id")):
      aid = _to_int(r.get("author_id"))
      if aid in author_by_id:
        author = author_by_id[aid]
      else:
        errors.append(f"автора з ID {r.get('author_id')} не існує")
    if author and author.lower() not in author_names and len(author.split()) < 2:
      errors.append("для нового автора вкажіть ім'я та прізвище")

    publisher = _clean_str(r.get("publisher")) if "publisher" in df.columns else ""
    if not publisher and "publisher_id" in df.columns and _clean_str(r.get("publisher_id")):
      pid = _to_int(r.get("publisher_id"))
      if pid in pub_by_id:
        publisher = pub_by_id[pid]
      else:
        errors.append(f"видавництва з ID {r.get('publisher_id')} не існує")

    genre = _clean_str(r.get("genre")) if "genre" in df.columns else ""

    status, message = "ok", "Буде додано"
    if errors:
      status, message = "error", "; ".join(errors)
    else:
      key = (title.lower(), author.lower(), publisher.lower())
      if key in seen:
        status, message = "duplicate", "Така книга вже є (пропущено)"
      else:
        seen.add(key)

    rows.append({
        "line": pos,
        "title": title,
        "author": author,
        "publisher": publisher,
        "genre": genre,
        "price": price,
        "cost_price": cost,
        "stock_quantity": stock,
        "year": year,
        "status": status,
        "message": message,
    })

  return pd.DataFrame(rows), ""


def import_books_dataframe(
    prepared: pd.DataFrame,
    user_id: int | None = None,
    file_name: str = "",
    file_format: str = "",
) -> tuple[bool, str]:

  to_add = prepared[prepared["status"] == "ok"]
  if to_add.empty:
    return False, "Немає жодного рядка для імпорту."

  conn = get_connection()
  cur = conn.cursor()
  try:
    cur.execute("BEGIN IMMEDIATE")
    cur.execute("SELECT id, TRIM(first_name || ' ' || last_name) FROM authors")
    authors = {name.lower(): aid for aid, name in cur.fetchall()}
    cur.execute("SELECT id, name FROM publishers")
    publishers = {name.lower(): pid for pid, name in cur.fetchall()}

    new_authors = new_publishers = 0
    for _, r in to_add.iterrows():
      author_id = None
      if r["author"]:
        key = r["author"].lower()
        if key not in authors:
          parts = r["author"].split()
          cur.execute(
              "INSERT INTO authors (first_name, last_name, country) VALUES (?, ?, ?)",
              (" ".join(parts[:-1]), parts[-1], ""),
          )
          authors[key] = cur.lastrowid
          new_authors += 1
        author_id = authors[key]

      publisher_id = None
      if r["publisher"]:
        key = r["publisher"].lower()
        if key not in publishers:
          cur.execute(
              "INSERT INTO publishers (name, city, email) VALUES (?, '', '')",
              (r["publisher"],),
          )
          publishers[key] = cur.lastrowid
          new_publishers += 1
        publisher_id = publishers[key]

      cur.execute(
          """
                INSERT INTO books (title, author_id, publisher_id, genre, price,
                                   stock_quantity, year, cost_price)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
          (
              r["title"],
              author_id,
              publisher_id,
              r["genre"],
              float(r["price"]),
              int(r["stock_quantity"]),
              None if pd.isna(r["year"]) else int(r["year"]),
              float(r["cost_price"]),
          ),
      )
    msg = f"Імпортовано книг: {len(to_add)}."
    if new_authors:
      msg += f" Нових авторів: {new_authors}."
    if new_publishers:
      msg += f" Нових видавництв: {new_publishers}."
    log_import(
        conn,
        "books",
        file_name,
        file_format,
        rows_total=len(prepared),
        rows_ok=len(to_add),
        rows_skipped=int((prepared["status"] == "duplicate").sum()),
        rows_error=int((prepared["status"] == "error").sum()),
        status="success",
        message=msg,
        user_id=user_id,
    )
    conn.commit()
    return True, msg
  except Exception as e:
    conn.rollback()
    log_import_failure(
        "books", file_name, file_format, len(prepared), str(e), user_id
    )
    return False, f"Помилка імпорту (жодних змін не збережено): {e}"
  finally:
    conn.close()