import pandas as pd
from database import get_connection


# --- КНИГИ ---
def get_books_dataframe():
  """Отримує всі книги з розширеною інформацією про автора та видавництво."""
  conn = get_connection()
  query = """
        SELECT 
            b.id AS "ID",
            b.title AS "Назва",
            a.first_name || ' ' || a.last_name AS "Автор",
            p.name AS "Видавництво",
            b.genre AS "Жанр",
            b.price AS "Ціна",
            b.stock_quantity AS "Залишок",
            b.year AS "Рік"
        FROM books b
        LEFT JOIN authors a ON b.author_id = a.id
        LEFT JOIN publishers p ON b.publisher_id = p.id
        ORDER BY b.id DESC
    """
  df = pd.read_sql_query(query, conn)
  conn.close()
  return df


def add_book(
    title: str,
    author_id: int,
    publisher_id: int,
    genre: str,
    price: float,
    stock: int,
    year: int,
    cost_price: float,
) -> tuple[bool, str]:
  if not title.strip():
    return False, "Назва книги не може бути порожньою!"
  if price < 0 or stock < 0 or cost_price < 0:
    return False, "Ціна, собівартість та залишок не можуть бути від'ємними!"
  if stock > 0 and cost_price <= 0:
    return False, (
        "Вкажіть собівартість (більше 0) для книги з початковим залишком -"
        " вона потрібна для розрахунку прибутку."
    )

  conn = None
  try:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(
        """
            INSERT INTO books (title, author_id, publisher_id, genre, price,
                               stock_quantity, year, cost_price)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            title.strip(),
            author_id,
            publisher_id,
            genre.strip(),
            price,
            stock,
            year,
            cost_price,
        ),
    )
    conn.commit()
    return True, f"Книгу «{title}» успішно додано до каталогу!"
  except Exception as e:
    return False, f"Помилка додавання книги: {str(e)}"
  finally:
    if conn:
      conn.close()


def get_book_cost(book_id: int) -> float:
  """Поточна собівартість книги (остання закупівельна ціна)."""
  conn = get_connection()
  cursor = conn.cursor()
  cursor.execute("SELECT cost_price FROM books WHERE id = ?", (book_id,))
  row = cursor.fetchone()
  conn.close()
  return float(row[0]) if row and row[0] is not None else 0.0


def update_book(
    book_id: int,
    title: str,
    author_id: int,
    publisher_id: int,
    genre: str,
    price: float,
    stock: int,
    year: int,
    cost_price: float | None = None,
) -> tuple[bool, str]:
 
  if cost_price is not None and cost_price < 0:
    return False, "Собівартість не може бути від'ємною!"

  conn = None
  try:
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(
        "SELECT stock_quantity FROM books WHERE id = ?", (book_id,)
    )
    row = cursor.fetchone()
    if not row:
      return False, "Книгу не знайдено!"
    old_stock = int(row[0])

    fields = (
        "title = ?, author_id = ?, publisher_id = ?, genre = ?, price = ?,"
        " stock_quantity = ?, year = ?"
    )
    params = [
        title.strip(),
        author_id,
        publisher_id,
        genre.strip(),
        price,
        stock,
        year,
    ]
    if cost_price is not None:
      fields += ", cost_price = ?"
      params.append(float(cost_price))
    params.append(book_id)
    cursor.execute(f"UPDATE books SET {fields} WHERE id = ?", params)

    delta = int(stock) - old_stock
    if delta != 0:
      cursor.execute(
          "INSERT INTO stock_movements (book_id, movement_type,"
          " quantity_change, note) VALUES (?, 'adjustment', ?, ?)",
          (book_id, delta, "Ручне коригування залишку в каталозі"),
      )

    conn.commit()
    return True, "Дані книги успішно оновлено!"
  except Exception as e:
    if conn:
      conn.rollback()
    return False, f"Помилка оновлення: {str(e)}"
  finally:
    if conn:
      conn.close()


def delete_book(book_id: int) -> tuple[bool, str]:
  """Видаляє книгу з каталогу."""
  try:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT (SELECT COUNT(*) FROM sale_items WHERE book_id = ?)"
        " + (SELECT COUNT(*) FROM supply_items WHERE book_id = ?)",
        (book_id, book_id),
    )
    if cursor.fetchone()[0] > 0:
      conn.close()
      return (
          False,
          "Неможливо видалити книгу, оскільки за нею вже зафіксовані"
          " продажі або поставки в історії!",
      )

    cursor.execute("DELETE FROM books WHERE id = ?", (book_id,))
    conn.commit()
    conn.close()
    return True, "Книгу успішно видалено з каталогу!"
  except Exception as e:
    return False, f"Помилка видалення: {str(e)}"


# --- АВТОРИ ---
def get_authors_dataframe():
  """Отримує список авторів."""
  conn = get_connection()
  df = pd.read_sql_query(
      """
        SELECT 
            id AS "ID", 
            first_name AS "Ім'я", 
            last_name AS "Прізвище", 
            country AS "Країна" 
        FROM authors ORDER BY id DESC
    """,
      conn,
  )
  conn.close()
  return df


def add_author(
    first_name: str, last_name: str, country: str
) -> tuple[bool, str]:
  """Додає нового автора."""
  if not first_name.strip() or not last_name.strip():
    return False, "Ім'я та прізвище автора є обов'язковими!"
  try:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(
        "INSERT INTO authors (first_name, last_name, country) VALUES (?, ?, ?)",
        (first_name.strip(), last_name.strip(), country.strip()),
    )
    conn.commit()
    conn.close()
    return True, f"Автора «{first_name} {last_name}» успішно додано!"
  except Exception as e:
    return False, f"Помилка: {str(e)}"


def update_author(
    author_id: int, first_name: str, last_name: str, country: str
) -> tuple[bool, str]:
  """Оновлює дані автора."""
  try:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(
        """
            UPDATE authors 
            SET first_name = ?, last_name = ?, country = ?
            WHERE id = ?
        """,
        (first_name.strip(), last_name.strip(), country.strip(), author_id),
    )
    conn.commit()
    conn.close()
    return True, "Дані автора оновлено!"
  except Exception as e:
    return False, f"Помилка: {str(e)}"


def delete_author(author_id: int) -> tuple[bool, str]:
  """Видаляє автора, якщо немає прив'язаних книг."""
  try:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT COUNT(*) FROM books WHERE author_id = ?", (author_id,))
    if cursor.fetchone()[0] > 0:
      conn.close()
      return (
          False,
          "Неможливо видалити автора, у якого є прив'язані книги в каталозі!",
      )

    cursor.execute("DELETE FROM authors WHERE id = ?", (author_id,))
    conn.commit()
    conn.close()
    return True, "Автора успішно видалено!"
  except Exception as e:
    return False, f"Помилка: {str(e)}"


# --- ВИДАВНИЦТВА ---
def get_publishers_dataframe():
  """Отримує список видавництв."""
  conn = get_connection()
  df = pd.read_sql_query(
      """
        SELECT 
            id AS "ID", 
            name AS "Назва", 
            city AS "Місто", 
            email AS "Email" 
        FROM publishers ORDER BY id DESC
    """,
      conn,
  )
  conn.close()
  return df


def add_publisher(name: str, city: str, email: str) -> tuple[bool, str]:
  """Додає нове видавництво."""
  if not name.strip():
    return False, "Назва видавництва обов'язкова!"
  try:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(
        "INSERT INTO publishers (name, city, email) VALUES (?, ?, ?)",
        (name.strip(), city.strip(), email.strip()),
    )
    conn.commit()
    conn.close()
    return True, f"Видавництво «{name}» успішно додано!"
  except Exception as e:
    return False, f"Помилка: {str(e)}"


def update_publisher(
    pub_id: int, name: str, city: str, email: str
) -> tuple[bool, str]:
  """Оновлює дані видавництва."""
  try:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(
        """
            UPDATE publishers 
            SET name = ?, city = ?, email = ?
            WHERE id = ?
        """,
        (name.strip(), city.strip(), email.strip(), pub_id),
    )
    conn.commit()
    conn.close()
    return True, "Дані видавництва оновлено!"
  except Exception as e:
    return False, f"Помилка: {str(e)}"


def delete_publisher(pub_id: int) -> tuple[bool, str]:
  """Видаляє видавництво, якщо немає прив'язаних книг."""
  try:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT COUNT(*) FROM books WHERE publisher_id = ?", (pub_id,)
    )
    if cursor.fetchone()[0] > 0:
      conn.close()
      return (
          False,
          "Неможливо видалити видавництво, яке прив'язане до книг у каталозі!",
      )

    cursor.execute("DELETE FROM publishers WHERE id = ?", (pub_id,))
    conn.commit()
    conn.close()
    return True, "Видавництво успішно видалено!"
  except Exception as e:
    return False, f"Помилка: {str(e)}"