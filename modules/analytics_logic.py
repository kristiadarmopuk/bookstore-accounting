import datetime
import pandas as pd
from database import get_connection

PERIODS = {
    "По днях": "day",
    "По тижнях": "week",
    "По місяцях": "month",
    "По роках": "year",
}


def get_sales_date_range() -> tuple[datetime.date | None, datetime.date | None]:
  """Перша й остання дата продажів (для значень фільтра за замовчуванням)."""
  conn = get_connection()
  cur = conn.cursor()
  cur.execute("SELECT MIN(DATE(sale_date)), MAX(DATE(sale_date)) FROM sales")
  first, last = cur.fetchone()
  conn.close()
  if not first:
    return None, None
  return (
      datetime.date.fromisoformat(first),
      datetime.date.fromisoformat(last),
  )


def get_sales_detail(
    start_date: datetime.date, end_date: datetime.date
) -> pd.DataFrame:
  """Позиції продажів за період (включно з обома датами)."""
  conn = get_connection()
  df = pd.read_sql_query(
      """
        SELECT * FROM v_sales_detail
        WHERE sale_day BETWEEN ? AND ?
        ORDER BY sale_date
    """,
      conn,
      params=(start_date.isoformat(), end_date.isoformat()),
  )
  conn.close()
  df["sale_dt"] = pd.to_datetime(df["sale_date"])
  return df


def compute_kpis(df: pd.DataFrame) -> dict:
  """Основні показники за вибраними даними."""
  revenue = float(df["revenue"].sum())
  profit = float(df["profit"].sum())
  checks = int(df["sale_id"].nunique())
  return {
      "revenue": revenue,
      "profit": profit,
      "margin": profit / revenue * 100 if revenue else 0.0,
      "items_sold": int(df["quantity"].sum()),
      "checks": checks,
      "avg_check": revenue / checks if checks else 0.0,
  }


def sales_dynamics(df: pd.DataFrame, period: str) -> pd.DataFrame:
  """Виторг і прибуток, згруповані за днем / тижнем / місяцем / роком."""
  dt = df["sale_dt"]
  if period == "day":
    key = dt.dt.date
  elif period == "week":
    key = dt.dt.to_period("W").astype(str)
  elif period == "month":
    key = dt.dt.to_period("M").astype(str)
  else:
    key = dt.dt.year.astype(str)

  out = (
      df.assign(period_key=key)
      .groupby("period_key")[["revenue", "profit"]]
      .sum()
      .reset_index()
  )
  out.columns = ["Період", "Виторг (грн)", "Прибуток (грн)"]
  return out


def group_revenue(df: pd.DataFrame, column: str, label: str) -> pd.DataFrame:
  """Виторг за категорією (жанр, видавництво тощо), від більшого до меншого."""
  out = (
      df.assign(**{column: df[column].fillna("Не вказано")})
      .groupby(column)["revenue"]
      .sum()
      .sort_values(ascending=False)
      .reset_index()
  )
  out.columns = [label, "Виторг"]
  return out


def cashier_stats(df: pd.DataFrame) -> pd.DataFrame:
  """Статистика продажів за касирами: чеки, кількість книг, виторг, прибуток, середній чек і частка в загальному виторгу."""
  out = (
      df.assign(cashier=df["cashier"].fillna("Не вказано"))
      .groupby("cashier")
      .agg(
          checks=("sale_id", "nunique"),
          items=("quantity", "sum"),
          revenue=("revenue", "sum"),
          profit=("profit", "sum"),
      )
      .reset_index()
  )
  out["avg_check"] = out["revenue"] / out["checks"]
  total = out["revenue"].sum()
  out["share"] = out["revenue"] / total * 100 if total else 0.0
  out = out.sort_values("revenue", ascending=False)
  out.columns = [
      "Касир",
      "Чеків",
      "Продано (шт.)",
      "Виторг (грн)",
      "Прибуток (грн)",
      "Середній чек (грн)",
      "Частка виторгу (%)",
  ]
  return out


def top_books(df: pd.DataFrame, limit: int = 10) -> pd.DataFrame:
  """Найприбутковіші за виторгом книги."""
  out = (
      df.assign(publisher_name=df["publisher_name"].fillna("Не вказано"))
      .groupby(["book_title", "publisher_name"])
      .agg(
          sold=("quantity", "sum"),
          revenue=("revenue", "sum"),
          profit=("profit", "sum"),
      )
      .reset_index()
      .sort_values("revenue", ascending=False)
      .head(limit)
  )
  out.columns = [
      "Назва книги",
      "Видавництво",
      "Продано (шт.)",
      "Виторг (грн)",
      "Прибуток (грн)",
  ]
  return out


def sales_export_dataframe(df: pd.DataFrame) -> pd.DataFrame:
  """Таблиця для експорту: одна позиція чека - один рядок."""
  out = df[
      [
          "sale_id",
          "sale_date",
          "cashier",
          "customer",
          "payment_type",
          "book_title",
          "genre",
          "publisher_name",
          "author_name",
          "quantity",
          "price",
          "discount_percent",
          "revenue",
          "cost",
          "profit",
      ]
  ].copy()
  out.columns = [
      "Чек №",
      "Дата",
      "Касир",
      "Клієнт",
      "Оплата",
      "Книга",
      "Жанр",
      "Видавництво",
      "Автор",
      "Кількість",
      "Ціна",
      "Знижка (%)",
      "Виторг (грн)",
      "Собівартість (грн)",
      "Прибуток (грн)",
  ]
  return out