from database import get_connection, hash_password, verify_password
from models import ROLES, User


def authenticate_user(username: str, password: str):
  """Перевіряє логін і пароль (bcrypt). Повертає User або None."""
  conn = get_connection()
  cursor = conn.cursor()

  cursor.execute(
      "SELECT id, username, password_hash, role FROM users WHERE username = ?",
      (username,),
  )
  user = cursor.fetchone()
  conn.close()

  if user:
    stored_hash = user[2]
    if verify_password(password, stored_hash):
      return User(id=user[0], username=user[1], role=user[3])

  return None


def register_user(username: str, password: str, role: str) -> tuple[bool, str]:
  """Додає нового користувача до системи (доступно тільки адміністратору)."""
  if role not in ROLES:
    return False, "Некоректна роль користувача!"

  if not username.strip() or not password.strip():
    return False, "Логін і пароль не можуть бути порожніми!"

  conn = get_connection()
  cursor = conn.cursor()

  cursor.execute("SELECT id FROM users WHERE username = ?", (username,))
  if cursor.fetchone():
    conn.close()
    return False, f"Користувач із логіном '{username}' вже існує!"

  try:
    from database import hash_password

    password_hash = hash_password(password)
    cursor.execute(
        "INSERT INTO users (username, password_hash, role) VALUES (?, ?, ?)",
        (username, password_hash, role),
    )
    conn.commit()
    conn.close()
    return True, "Користувача успішно створено!"
  except Exception as e:
    conn.close()
    return False, f"Помилка бази даних: {str(e)}"


def get_all_users():
  """Повертає список усіх користувачів системи для панелі адміністратора."""
  conn = get_connection()
  cursor = conn.cursor()
  cursor.execute("SELECT id, username, role FROM users")
  users = cursor.fetchall()
  conn.close()

  result = []
  for u in users:
    result.append({"ID": u[0], "Логін": u[1], "Роль": u[2]})
  return result


def _count_admins(cursor) -> int:
  cursor.execute("SELECT COUNT(*) FROM users WHERE role = 'admin'")
  return cursor.fetchone()[0]


def update_user(
    user_id: int,
    username: str,
    role: str,
    new_password: str = "",
    acting_user_id: int | None = None,
) -> tuple[bool, str]:
  """Змінює логін і роль користувача, за потреби - пароль."""
  username = (username or "").strip()
  if role not in ROLES:
    return False, "Некоректна роль користувача!"
  if not username:
    return False, "Логін не може бути порожнім!"
  if new_password and not new_password.strip():
    return False, "Пароль не може складатися лише з пробілів!"

  conn = get_connection()
  cursor = conn.cursor()
  try:
    cursor.execute("SELECT role FROM users WHERE id = ?", (user_id,))
    row = cursor.fetchone()
    if not row:
      return False, "Користувача не знайдено!"
    old_role = row[0]

    if acting_user_id == user_id and role != old_role:
      return False, "Не можна змінити роль власного облікового запису!"
    if old_role == "admin" and role != "admin" and _count_admins(cursor) <= 1:
      return False, "Не можна зняти роль адміністратора з останнього адміністратора!"

    cursor.execute(
        "SELECT 1 FROM users WHERE username = ? AND id <> ?",
        (username, user_id),
    )
    if cursor.fetchone():
      return False, f"Логін '{username}' вже зайнятий іншим користувачем!"

    if new_password:
      cursor.execute(
          "UPDATE users SET username = ?, role = ?, password_hash = ?"
          " WHERE id = ?",
          (username, role, hash_password(new_password), user_id),
      )
    else:
      cursor.execute(
          "UPDATE users SET username = ?, role = ? WHERE id = ?",
          (username, role, user_id),
      )
    conn.commit()
    msg = f"Дані користувача «{username}» оновлено!"
    if new_password:
      msg += " Пароль змінено."
    return True, msg
  except Exception as e:
    conn.rollback()
    return False, f"Помилка бази даних: {str(e)}"
  finally:
    conn.close()


def delete_user(user_id: int, acting_user_id: int | None = None) -> tuple[bool, str]:
  """Видаляє користувача."""
  if acting_user_id is not None and user_id == acting_user_id:
    return False, "Не можна видалити власний обліковий запис!"

  conn = get_connection()
  cursor = conn.cursor()
  try:
    cursor.execute("SELECT username, role FROM users WHERE id = ?", (user_id,))
    row = cursor.fetchone()
    if not row:
      return False, "Користувача не знайдено!"
    username, role = row

    if role == "admin" and _count_admins(cursor) <= 1:
      return False, "Не можна видалити останнього адміністратора!"

    cursor.execute(
        "SELECT (SELECT COUNT(*) FROM sales WHERE user_id = ?)"
        " + (SELECT COUNT(*) FROM supplies WHERE user_id = ?)",
        (user_id, user_id),
    )
    if cursor.fetchone()[0] > 0:
      return False, (
          f"Неможливо видалити «{username}»: цей користувач вже оформлював"
          " продажі або поставки, і вони лишаються в історії."
      )

    cursor.execute("DELETE FROM users WHERE id = ?", (user_id,))
    conn.commit()
    return True, f"Користувача «{username}» видалено!"
  except Exception as e:
    conn.rollback()
    return False, f"Помилка бази даних: {str(e)}"
  finally:
    conn.close()