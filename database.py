import os
import sqlite3
from datetime import datetime

import bcrypt

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_NAME = os.path.join(BASE_DIR, "bookstore.db")

# ПІДКЛЮЧЕННЯ ТА ПАРОЛІ
def get_connection():
  """Повертає з'єднання з базою даних SQLite."""
  conn = sqlite3.connect(DB_NAME, timeout=15)
  conn.execute("PRAGMA foreign_keys = ON;")
  conn.execute("PRAGMA journal_mode = WAL;")
  return conn


def hash_password(password: str) -> str:
  """Хешує пароль за допомогою bcrypt для безпечного зберігання."""
  return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode(
      "utf-8"
  )


def verify_password(password: str, hashed_password: str) -> bool:
  """Перевіряє, чи відповідає введений пароль збереженому хешу."""
  # Якщо пароль збережено як bytes або str, приводимо до правильного формату
  if isinstance(hashed_password, str):
    hashed_password = hashed_password.encode("utf-8")
  return bcrypt.checkpw(password.encode("utf-8"), hashed_password)

# ДОПОМІЖНІ ФУНКЦІЇ ДЛЯ МІГРАЦІЇ
def _table_exists(cursor, name: str) -> bool:
  cursor.execute(
      "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
  )
  return cursor.fetchone() is not None


def _column_exists(cursor, table: str, column: str) -> bool:
  cursor.execute(f"PRAGMA table_info({table})")
  return any(row[1] == column for row in cursor.fetchall())


def _backup_database(reason: str) -> str | None:
  """Робить копію файлу БД перед зміною структури (щоб нічого не втратити)."""
  if not os.path.exists(DB_NAME) or os.path.getsize(DB_NAME) == 0:
    return None
  stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
  backup_path = os.path.join(BASE_DIR, f"bookstore_backup_{reason}_{stamp}.db")
  src = sqlite3.connect(DB_NAME)
  dst = sqlite3.connect(backup_path)
  with dst:
    src.backup(dst)
  src.close()
  dst.close()
  return backup_path

# СТВОРЕННЯ ТАБЛИЦЬ
def _create_tables(cursor):
  # 1. Користувачі системи (ролі: admin, cashier, analyst)
  cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL
        )
    """)

  # 2. Видавництва
  cursor.execute("""
        CREATE TABLE IF NOT EXISTS publishers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE NOT NULL,
            city TEXT,
            email TEXT
        )
    """)

  # 3. Автори
  cursor.execute("""
        CREATE TABLE IF NOT EXISTS authors (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            first_name TEXT NOT NULL,
            last_name TEXT NOT NULL,
            country TEXT
        )
    """)

  # 4. Клієнти (програма лояльності зі знижками)
  cursor.execute("""
        CREATE TABLE IF NOT EXISTS customers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            full_name TEXT NOT NULL,
            phone TEXT UNIQUE NOT NULL,
            discount_percent INTEGER DEFAULT 0
        )
    """)

  # 5. Книги (cost_price - собівартість, остання закупівельна ціна)
  cursor.execute("""
        CREATE TABLE IF NOT EXISTS books (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            author_id INTEGER,
            publisher_id INTEGER,
            genre TEXT,
            price REAL NOT NULL,
            stock_quantity INTEGER NOT NULL,
            year INTEGER,
            cost_price REAL NOT NULL DEFAULT 0,
            FOREIGN KEY (author_id) REFERENCES authors(id) ON DELETE SET NULL,
            FOREIGN KEY (publisher_id) REFERENCES publishers(id) ON DELETE SET NULL
        )
    """)

  # 6. Чеки (шапка). Одна покупка = один запис.
  cursor.execute("""
        CREATE TABLE IF NOT EXISTS sales (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            customer_id INTEGER,
            sale_date TIMESTAMP DEFAULT (datetime('now', 'localtime')),
            payment_type TEXT NOT NULL DEFAULT 'Готівка',
            discount_percent INTEGER NOT NULL DEFAULT 0,
            subtotal REAL NOT NULL DEFAULT 0,
            total_amount REAL NOT NULL DEFAULT 0,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL,
            FOREIGN KEY (customer_id) REFERENCES customers(id) ON DELETE SET NULL
        )
    """)

  # 7. Позиції чека. price - ціна за одиницю на момент продажу (без знижки), cost_price - собівартість на момент продажу, line_total - сума після знижки.
  cursor.execute("""
        CREATE TABLE IF NOT EXISTS sale_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sale_id INTEGER NOT NULL,
            book_id INTEGER NOT NULL,
            quantity INTEGER NOT NULL CHECK (quantity > 0),
            price REAL NOT NULL CHECK (price >= 0),
            cost_price REAL NOT NULL DEFAULT 0,
            line_total REAL NOT NULL DEFAULT 0,
            FOREIGN KEY (sale_id) REFERENCES sales(id) ON DELETE CASCADE,
            FOREIGN KEY (book_id) REFERENCES books(id) ON DELETE RESTRICT
        )
    """)

  # 8. Поставки (шапка накладної надходження)
  cursor.execute("""
        CREATE TABLE IF NOT EXISTS supplies (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            publisher_id INTEGER,
            user_id INTEGER,
            supply_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            total_amount REAL NOT NULL,
            FOREIGN KEY (publisher_id) REFERENCES publishers(id) ON DELETE SET NULL,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL
        )
    """)

  # 9. Деталі поставки (позиції у накладній)
  cursor.execute("""
        CREATE TABLE IF NOT EXISTS supply_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            supply_id INTEGER NOT NULL,
            book_id INTEGER NOT NULL,
            quantity INTEGER NOT NULL,
            purchase_price REAL NOT NULL,
            FOREIGN KEY (supply_id) REFERENCES supplies(id) ON DELETE CASCADE,
            FOREIGN KEY (book_id) REFERENCES books(id) ON DELETE CASCADE
        )
    """)

  # 10. Журнал руху товарів (заповнюється ТРИГЕРАМИ)
  cursor.execute("""
        CREATE TABLE IF NOT EXISTS stock_movements (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            book_id INTEGER NOT NULL,
            movement_type TEXT NOT NULL,
            quantity_change INTEGER NOT NULL,
            reference_id INTEGER,
            movement_date TIMESTAMP DEFAULT (datetime('now', 'localtime')),
            note TEXT,
            FOREIGN KEY (book_id) REFERENCES books(id) ON DELETE CASCADE
        )
    """)

  # 11. Журнал імпорту (метадані ETL: що, коли, ким і з яким результатом завантажено з файлів)
  cursor.execute("""
        CREATE TABLE IF NOT EXISTS import_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            source_type TEXT NOT NULL
                CHECK (source_type IN ('books', 'supply')),
            file_name TEXT,
            file_format TEXT,
            rows_total INTEGER NOT NULL DEFAULT 0,
            rows_ok INTEGER NOT NULL DEFAULT 0,
            rows_skipped INTEGER NOT NULL DEFAULT 0,
            rows_error INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL CHECK (status IN ('success', 'failed')),
            message TEXT,
            user_id INTEGER,
            supply_id INTEGER,
            created_at TIMESTAMP DEFAULT (datetime('now', 'localtime')),
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL,
            FOREIGN KEY (supply_id) REFERENCES supplies(id) ON DELETE SET NULL
        )
    """)


def _drop_obsolete_objects(cursor):
  cursor.execute("DROP TRIGGER IF EXISTS trg_books_price_history")
  cursor.execute("DROP TABLE IF EXISTS price_history")
  cursor.execute("DROP TABLE IF EXISTS audit_log")

# МІГРАЦІЯ СТАРОЇ СТРУКТУРИ (sales: один рядок = одна книга -> чек + позиції)
def _add_cost_price_if_missing(cursor):
  """Додає собівартість у books та заповнює її з історії поставок."""
  if _column_exists(cursor, "books", "cost_price"):
    return
  cursor.execute(
      "ALTER TABLE books ADD COLUMN cost_price REAL NOT NULL DEFAULT 0"
  )
  cursor.execute("""
        UPDATE books SET cost_price = COALESCE(
            (SELECT si.purchase_price FROM supply_items si
             WHERE si.book_id = books.id ORDER BY si.id DESC LIMIT 1),
            ROUND(price * 0.62, 2)
        )
    """)

def _legacy_sales_present(cursor) -> bool:
  """Стара таблиця sales має колонку book_id (кожен рядок = окрема книга)."""
  return _table_exists(cursor, "sales") and _column_exists(
      cursor, "sales", "book_id"
  )


def _migrate_legacy_sales(cursor):
  """Переносить старі продажі з sales_legacy в нову структуру sales + sale_items."""
  cursor.execute("SELECT COALESCE(SUM(total_price), 0) FROM sales_legacy")
  old_revenue = round(cursor.fetchone()[0], 2)

  cursor.execute("""
        SELECT sl.id, sl.book_id, sl.user_id, sl.customer_id, sl.quantity,
               sl.total_price, sl.sale_date, sl.payment_type,
               COALESCE(c.discount_percent, 0)
        FROM sales_legacy sl
        LEFT JOIN customers c ON c.id = sl.customer_id
        ORDER BY sl.id
    """)
  rows = cursor.fetchall()

  receipts: dict = {}
  for r in rows:
    key = (r[6], r[2], r[3], r[7])
    receipts.setdefault(key, []).append(r)

  for (sale_date, user_id, customer_id, payment), items in receipts.items():
    discount = items[0][8]
    subtotal = 0.0
    total = 0.0
    prepared = []
    for (_, book_id, _, _, qty, total_price, _, _, disc) in items:
      factor = 1 - disc / 100
      unit_price = round(total_price / qty / factor, 2) if factor else 0.0
      subtotal += unit_price * qty
      total += total_price
      prepared.append((book_id, qty, unit_price, total_price))

    cursor.execute(
        """
            INSERT INTO sales (user_id, customer_id, sale_date, payment_type,
                               discount_percent, subtotal, total_amount)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            user_id,
            customer_id,
            sale_date,
            payment or "Готівка",
            discount,
            round(subtotal, 2),
            round(total, 2),
        ),
    )
    sale_id = cursor.lastrowid

    for book_id, qty, unit_price, line_total in prepared:
      if book_id is None:
        continue  # книгу вже видалено з каталогу, позицію не відновити
      cursor.execute(
          "SELECT cost_price FROM books WHERE id = ?", (book_id,)
      )
      b = cursor.fetchone()
      cost = b[0] if b else 0.0
      cursor.execute(
          """
                INSERT INTO sale_items (sale_id, book_id, quantity, price,
                                        cost_price, line_total)
                VALUES (?, ?, ?, ?, ?, ?)
            """,
          (sale_id, book_id, qty, unit_price, cost, round(line_total, 2)),
      )

  cursor.execute("SELECT COALESCE(SUM(total_amount), 0) FROM sales")
  new_revenue = round(cursor.fetchone()[0], 2)
  if abs(old_revenue - new_revenue) > 0.01:
    raise RuntimeError(
        f"Міграція скасована: виручка до ({old_revenue}) і після"
        f" ({new_revenue}) не збігається!"
    )

  cursor.execute("DROP TABLE sales_legacy")
  print(
      f"Міграцію продажів завершено: {len(rows)} старих записів ->"
      f" {len(receipts)} чеків."
  )

# ІНДЕКСИ, ПРЕДСТАВЛЕННЯ, ТРИГЕРИ
def _create_indexes(cursor):
  indexes = [
      "CREATE INDEX IF NOT EXISTS idx_books_title ON books(title)",
      "CREATE INDEX IF NOT EXISTS idx_books_author ON books(author_id)",
      "CREATE INDEX IF NOT EXISTS idx_books_publisher ON books(publisher_id)",
      "CREATE INDEX IF NOT EXISTS idx_sales_date ON sales(sale_date)",
      "CREATE INDEX IF NOT EXISTS idx_sales_customer ON sales(customer_id)",
      "CREATE INDEX IF NOT EXISTS idx_sale_items_sale ON sale_items(sale_id)",
      "CREATE INDEX IF NOT EXISTS idx_sale_items_book ON sale_items(book_id)",
      "CREATE INDEX IF NOT EXISTS idx_supply_items_supply ON supply_items(supply_id)",
      "CREATE INDEX IF NOT EXISTS idx_supply_items_book ON supply_items(book_id)",
      "CREATE INDEX IF NOT EXISTS idx_movements_book ON stock_movements(book_id)",
      "CREATE INDEX IF NOT EXISTS idx_movements_date ON stock_movements(movement_date)",
      "CREATE INDEX IF NOT EXISTS idx_import_log_date ON import_log(created_at)",
  ]
  for sql in indexes:
    cursor.execute(sql)


def _create_views(cursor):
  """Представлення для аналітики (плоска таблиця фактів продажів)."""
  cursor.execute("DROP VIEW IF EXISTS v_sales_detail")
  cursor.execute("""
        CREATE VIEW v_sales_detail AS
        SELECT
            s.id                       AS sale_id,
            s.sale_date                AS sale_date,
            DATE(s.sale_date)          AS sale_day,
            s.payment_type             AS payment_type,
            s.discount_percent         AS discount_percent,
            u.username                 AS cashier,
            c.full_name                AS customer,
            b.id                       AS book_id,
            b.title                    AS book_title,
            b.genre                    AS genre,
            p.name                     AS publisher_name,
            a.first_name || ' ' || a.last_name AS author_name,
            si.quantity                AS quantity,
            si.price                   AS price,
            si.line_total              AS revenue,
            si.quantity * si.cost_price AS cost,
            si.line_total - si.quantity * si.cost_price AS profit
        FROM sale_items si
        JOIN sales s            ON s.id = si.sale_id
        LEFT JOIN books b       ON b.id = si.book_id
        LEFT JOIN authors a     ON a.id = b.author_id
        LEFT JOIN publishers p  ON p.id = b.publisher_id
        LEFT JOIN users u       ON u.id = s.user_id
        LEFT JOIN customers c   ON c.id = s.customer_id
    """)

# ТРИГЕРИ
def _create_triggers(cursor):
  names = [
      "trg_books_validate_insert",
      "trg_books_validate_update",
      "trg_books_log_initial_stock",
      "trg_books_protect_delete",
      "trg_sale_items_check_stock",
      "trg_sale_items_after_insert",
      "trg_supply_items_validate",
      "trg_supply_items_after_insert",
  ]
  for n in names:
    cursor.execute(f"DROP TRIGGER IF EXISTS {n}")

  # --- Валідація книг (ціна, собівартість, залишок не можуть бути < 0) ---
  cursor.execute("""
        CREATE TRIGGER trg_books_validate_insert
        BEFORE INSERT ON books
        BEGIN
            SELECT RAISE(ABORT, 'Ціна, собівартість і залишок не можуть бути від''ємними!')
            WHERE NEW.price < 0 OR NEW.cost_price < 0 OR NEW.stock_quantity < 0;
        END
    """)
  cursor.execute("""
        CREATE TRIGGER trg_books_validate_update
        BEFORE UPDATE ON books
        BEGIN
            SELECT RAISE(ABORT, 'Ціна, собівартість і залишок не можуть бути від''ємними!')
            WHERE NEW.price < 0 OR NEW.cost_price < 0 OR NEW.stock_quantity < 0;
        END
    """)

  # --- Початковий залишок нової книги потрапляє в журнал руху ---
  cursor.execute("""
        CREATE TRIGGER trg_books_log_initial_stock
        AFTER INSERT ON books
        WHEN NEW.stock_quantity > 0
        BEGIN
            INSERT INTO stock_movements (book_id, movement_type, quantity_change, note)
            VALUES (NEW.id, 'initial', NEW.stock_quantity, 'Початковий залишок');
        END
    """)

  # --- Захист історії: книгу з продажами/поставками видалити не можна ---
  cursor.execute("""
        CREATE TRIGGER trg_books_protect_delete
        BEFORE DELETE ON books
        WHEN EXISTS (SELECT 1 FROM sale_items WHERE book_id = OLD.id)
          OR EXISTS (SELECT 1 FROM supply_items WHERE book_id = OLD.id)
        BEGIN
            SELECT RAISE(ABORT, 'Книгу не можна видалити: за нею є продажі або поставки в історії!');
        END
    """)

  # --- ПРОДАЖ: перевірка залишку ---
  cursor.execute("""
        CREATE TRIGGER trg_sale_items_check_stock
        BEFORE INSERT ON sale_items
        BEGIN
            SELECT RAISE(ABORT, 'Недостатньо товару на складі!')
            WHERE (SELECT stock_quantity FROM books WHERE id = NEW.book_id) < NEW.quantity;
        END
    """)

  # --- ПРОДАЖ: автоматичне списання залишку + запис у журнал руху ---
  cursor.execute("""
        CREATE TRIGGER trg_sale_items_after_insert
        AFTER INSERT ON sale_items
        BEGIN
            UPDATE books SET stock_quantity = stock_quantity - NEW.quantity
            WHERE id = NEW.book_id;
            INSERT INTO stock_movements (book_id, movement_type, quantity_change, reference_id, note)
            VALUES (NEW.book_id, 'sale', -NEW.quantity, NEW.sale_id,
                    'Продаж, чек №' || NEW.sale_id);
        END
    """)

  # --- ПОСТАВКА: перевірка позиції ---
  cursor.execute("""
        CREATE TRIGGER trg_supply_items_validate
        BEFORE INSERT ON supply_items
        BEGIN
            SELECT RAISE(ABORT, 'Кількість у поставці має бути додатною, а ціна - невід''ємною!')
            WHERE NEW.quantity <= 0 OR NEW.purchase_price < 0;
        END
    """)

  # --- ПОСТАВКА: автоматичне збільшення залишку, оновлення собівартості, журнал ---
  cursor.execute("""
        CREATE TRIGGER trg_supply_items_after_insert
        AFTER INSERT ON supply_items
        BEGIN
            UPDATE books
            SET stock_quantity = stock_quantity + NEW.quantity,
                cost_price = NEW.purchase_price
            WHERE id = NEW.book_id;
            INSERT INTO stock_movements (book_id, movement_type, quantity_change, reference_id, note)
            VALUES (NEW.book_id, 'supply', NEW.quantity, NEW.supply_id,
                    'Надходження, поставка №' || NEW.supply_id);
        END
    """)


def _backfill_opening_balance(cursor):
  """Книги, які існували до появи журналу, отримують запис початкового
  залишку, щоб сума руху = поточному залишку."""
  cursor.execute("""
        INSERT INTO stock_movements (book_id, movement_type, quantity_change, note)
        SELECT b.id, 'initial', b.stock_quantity,
               'Початковий залишок на момент запуску журналу'
        FROM books b
        WHERE b.stock_quantity > 0
          AND NOT EXISTS (SELECT 1 FROM stock_movements m WHERE m.book_id = b.id)
    """)

# ГОЛОВНА ФУНКЦІЯ ІНІЦІАЛІЗАЦІЇ
def init_db():
  """Створює/оновлює структуру БД та заповнює демонстраційні дані."""
  if os.path.exists(DB_NAME):
    probe = sqlite3.connect(DB_NAME)
    legacy = _legacy_sales_present(probe.cursor())
    probe.close()
    if legacy:
      path = _backup_database("before_migration")
      print(f"Створено резервну копію перед міграцією: {path}")

  conn = get_connection()
  conn.execute("PRAGMA foreign_keys = OFF;")
  cursor = conn.cursor()

  try:
    cursor.execute("BEGIN")

    legacy = _legacy_sales_present(cursor)
    if legacy:
      cursor.execute("ALTER TABLE sales RENAME TO sales_legacy")

    _create_tables(cursor)
    _add_cost_price_if_missing(cursor)

    if legacy:
      _migrate_legacy_sales(cursor)

    _drop_obsolete_objects(cursor)
    _create_indexes(cursor)
    _create_views(cursor)
    conn.commit()
  except Exception:
    conn.rollback()
    conn.close()
    raise

  conn.execute("PRAGMA foreign_keys = ON;")

  # --- ДЕМОНСТРАЦІЙНІ ДАНІ (тільки якщо відповідних записів ще немає) ---
  try:
    cursor.execute("BEGIN")
    _seed_demo_data(cursor)
    _backfill_opening_balance(cursor)
    _create_triggers(cursor)
    conn.commit()
  except Exception:
    conn.rollback()
    raise
  finally:
    conn.close()


def _seed_demo_data(cursor):
  # 1. Адміністратор та користувачі
  cursor.execute("SELECT COUNT(*) FROM users WHERE username = 'admin'")
  if cursor.fetchone()[0] == 0:
    cursor.execute(
        "INSERT INTO users (username, password_hash, role) VALUES (?, ?, ?)",
        ("admin", hash_password("admin123"), "admin"),
    )
    cursor.execute(
        "INSERT INTO users (username, password_hash, role) VALUES (?, ?, ?)",
        ("cashier1", hash_password("cashier123"), "cashier"),
    )
    print("Створено користувачів за замовчуванням (admin, cashier1)")

  # Аналітик для демонстрації розмежування ролей
  cursor.execute("SELECT COUNT(*) FROM users WHERE role = 'analyst'")
  if cursor.fetchone()[0] == 0:
    cursor.execute(
        "INSERT INTO users (username, password_hash, role) VALUES (?, ?, ?)",
        ("analyst1", hash_password("analyst123"), "analyst"),
    )

  # 2. Видавництва
  cursor.execute("SELECT COUNT(*) FROM publishers")
  if cursor.fetchone()[0] == 0:
    cursor.executemany(
        "INSERT INTO publishers (name, city, email) VALUES (?, ?, ?)",
        [
            ("Видавництво Старого Лева", "Львів", "info@starylev.com.ua"),
            ("КСД (Клуб Сімейного Дозвілля)", "Харків", "support@ksd.ua"),
            ("А-ба-ба-га-ла-ма-га", "Київ", "ababahalamaha@ukr.net"),
            ("Наш Формат", "Київ", "sales@nashformat.ua"),
        ],
    )

  # 3. Автори
  cursor.execute("SELECT COUNT(*) FROM authors")
  if cursor.fetchone()[0] == 0:
    cursor.executemany(
        "INSERT INTO authors (first_name, last_name, country) VALUES (?, ?, ?)",
        [
            ("Ліна", "Костенко", "Україна"),
            ("Тарас", "Шевченко", "Україна"),
            ("Стівен", "Кінг", "США"),
            ("Еріх Марія", "Ремарк", "Німеччина"),
            ("Джордж", "Оруелл", "Велика Британія"),
        ],
    )

  # 4. Клієнти
  cursor.execute("SELECT COUNT(*) FROM customers")
  if cursor.fetchone()[0] == 0:
    cursor.executemany(
        "INSERT INTO customers (full_name, phone, discount_percent) VALUES (?, ?, ?)",
        [
            ("Олександр Петренко", "+380671112233", 5),
            ("Марія Коваленко", "+380502223344", 3),
            ("Іван Франко", "+380933334455", 10),
        ],
    )

  # 5. Книги (собівартість = 62% від ціни продажу)
  cursor.execute("SELECT COUNT(*) FROM books")
  if cursor.fetchone()[0] == 0:
    books_data = [
        ("Кобзар", 2, 3, "Поезія", 250.0, 15, 2020),
        ("Маруся Чурай", 1, 1, "Поема", 210.0, 10, 2015),
        ("Записки українського самашедшого", 1, 1, "Роман", 320.0, 11, 2011),
        ("Воно", 3, 2, "Жахи", 490.0, 5, 2019),
        ("Три товариші", 4, 2, "Роман", 380.0, 8, 2018),
        ("1984", 5, 4, "Антиутопія", 290.0, 18, 2021),
    ]
    cursor.executemany(
        """
            INSERT INTO books (title, author_id, publisher_id, genre, price,
                               stock_quantity, year, cost_price)
            VALUES (?, ?, ?, ?, ?, ?, ?, ROUND(? * 0.62, 2))
        """,
        [row + (row[4],) for row in books_data],
    )

if __name__ == "__main__":
  init_db()
  print("Базу даних успішно ініціалізовано!")