from __future__ import annotations

from dataclasses import asdict, dataclass, field, fields

# Ролі користувачів системи
ROLE_ADMIN = "admin"
ROLE_CASHIER = "cashier"
ROLE_ANALYST = "analyst"
ROLES = [ROLE_ADMIN, ROLE_CASHIER, ROLE_ANALYST]

PAYMENT_TYPES = ["Готівка", "Картка"]


class DictAccess:
  """Доступ до полів dataclass-об'єкта як до елементів словника."""

  def __getitem__(self, key: str):
    if key not in {f.name for f in fields(self)}:
      raise KeyError(key)
    return getattr(self, key)

  def __setitem__(self, key: str, value) -> None:
    if key not in {f.name for f in fields(self)}:
      raise KeyError(key)
    setattr(self, key, value)

  def get(self, key: str, default=None):
    try:
      return self[key]
    except KeyError:
      return default

  def to_dict(self) -> dict:
    return asdict(self)

# Користувачі та клієнти
@dataclass
class User(DictAccess):
  """Працівник магазину, що працює з системою."""

  id: int
  username: str
  role: str

  def has_role(self, *roles: str) -> bool:
    return self.role in roles

  @property
  def is_admin(self) -> bool:
    return self.role == ROLE_ADMIN


@dataclass
class Customer(DictAccess):
  """Клієнт програми лояльності (знижка до 5% при швидкій реєстрації)."""

  id: int
  full_name: str
  phone: str
  discount_percent: int = 0

  def price_with_discount(self, amount: float) -> float:
    return round(amount * (1 - self.discount_percent / 100), 2)

# Каталог
@dataclass
class Author(DictAccess):
  id: int
  first_name: str
  last_name: str
  country: str = ""

  @property
  def full_name(self) -> str:
    return f"{self.first_name} {self.last_name}".strip()


@dataclass
class Publisher(DictAccess):
  id: int
  name: str
  city: str = ""
  email: str = ""


@dataclass
class Book(DictAccess):
  """Книга каталогу. cost_price - остання закупівельна ціна (собівартість)."""

  id: int
  title: str
  price: float
  stock_quantity: int
  cost_price: float = 0.0
  author_id: int | None = None
  publisher_id: int | None = None
  genre: str = ""
  year: int | None = None

  @property
  def margin_percent(self) -> float:
    """Націнка від роздрібної ціни, %."""
    return (self.price - self.cost_price) / self.price * 100 if self.price else 0.0

  def is_low_stock(self, threshold: int) -> bool:
    return self.stock_quantity <= threshold

# Продажі
@dataclass
class CartItem(DictAccess):
  """Позиція кошика касира до оформлення чека."""

  book_id: int
  title: str
  unit_price: float
  quantity: int
  max_stock: int = 0

  @property
  def line_total(self) -> float:
    return self.unit_price * self.quantity


@dataclass
class SaleItem(DictAccess):
  """Позиція чека: ціна й собівартість фіксуються на момент продажу."""

  id: int
  sale_id: int
  book_id: int
  quantity: int
  price: float
  cost_price: float
  line_total: float

  @property
  def profit(self) -> float:
    return self.line_total - self.quantity * self.cost_price


@dataclass
class Sale(DictAccess):
  """Шапка чека."""

  id: int
  user_id: int | None
  customer_id: int | None
  payment_type: str
  discount_percent: int
  subtotal: float
  total_amount: float
  sale_date: str = ""
  items: list[SaleItem] = field(default_factory=list)

  @property
  def profit(self) -> float:
    return sum(i.profit for i in self.items)

# Поставки та журнали
@dataclass
class SupplyItem(DictAccess):
  id: int
  supply_id: int
  book_id: int
  quantity: int
  purchase_price: float

  @property
  def line_total(self) -> float:
    return self.quantity * self.purchase_price


@dataclass
class Supply(DictAccess):
  """Шапка накладної поставки від видавництва."""

  id: int
  publisher_id: int | None
  user_id: int | None
  total_amount: float
  supply_date: str = ""
  items: list[SupplyItem] = field(default_factory=list)


@dataclass
class StockMovement(DictAccess):
  """Запис журналу руху товару (initial / supply / sale / adjustment)."""

  id: int
  book_id: int
  movement_type: str
  quantity_change: int
  reference_id: int | None = None
  movement_date: str = ""
  note: str = ""


@dataclass
class ImportLog(DictAccess):
  """Метадані ETL: запис про кожен імпорт файлу (каталог або накладна)."""

  id: int
  source_type: str
  status: str
  file_name: str = ""
  file_format: str = ""
  rows_total: int = 0
  rows_ok: int = 0
  rows_skipped: int = 0
  rows_error: int = 0
  message: str = ""
  user_id: int | None = None
  supply_id: int | None = None
  created_at: str = ""