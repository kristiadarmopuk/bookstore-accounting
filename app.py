import streamlit as st

st.set_page_config(
    page_title="Автоматизація обліку книжкового магазину",
    page_icon="📚",
    layout="wide",
)

from database import init_db
from modules.stock_logic import LOW_STOCK_THRESHOLD, get_low_stock_count
from views.analytics_view import render_analytics_view
from views.inventory_view import render_inventory_view
from views.journal_view import render_journal_view
from views.login_view import render_login_view
from views.receipts_view import render_receipts_view
from views.sales_view import render_sales_view
from views.stock_view import render_stock_view
from views.supplies_view import render_supplies_view
from views.users_view import render_users_view

PAGES = [
    {
        "label": "🛒 Оформлення продажу (Каса)",
        "roles": ["admin", "cashier"],
        "render": render_sales_view,
    },
    {
        "label": "🧾 Чеки",
        "roles": ["admin", "cashier", "analyst"],
        "render": render_receipts_view,
    },
    {
        "label": "📚 Каталог та склад",
        "roles": ["admin", "cashier"],
        "render": render_inventory_view,
    },
    {
        "label": "📦 Залишки на складі",
        "roles": ["admin", "cashier", "analyst"],
        "render": render_stock_view,
    },
    {
        "label": "📒 Журнал руху товару",
        "roles": ["admin", "analyst"],
        "render": render_journal_view,
    },
    {
        "label": "🚚 Поставки товарів",
        "roles": ["admin"],
        "render": render_supplies_view,
    },
    {
        "label": "📊 Аналітика продажів",
        "roles": ["admin", "analyst"],
        "render": render_analytics_view,
    },
    {
        "label": "👥 Управління користувачами",
        "roles": ["admin"],
        "render": render_users_view,
    },
]

ROLE_LABELS = {
    "admin": "👑 Адміністратор",
    "cashier": "🧾 Касир",
    "analyst": "📈 Аналітик",
}

STOCK_PAGE_LABEL = "📦 Залишки на складі"


# Кешування ініціалізацію БД, щоб вона НЕ викликалася при кожному кліці!
@st.cache_resource
def setup_database():
  init_db()
  return True


setup_database()


def go_to_page(label: str):
  """Перемикає розділ меню (викликається кліком по кнопці)."""
  st.session_state["nav_choice"] = label


def render_sidebar(user: dict, pages: list[dict]) -> dict:
  """Малює бокову панель і повертає обраний розділ."""
  role = user["role"]

  st.sidebar.title("📚 Книжковий магазин")
  st.sidebar.caption("Облік товарів та аналіз продажів")
  st.sidebar.divider()

  st.sidebar.markdown(f"👤 **{user['username']}**")
  st.sidebar.markdown(ROLE_LABELS.get(role, role.upper()))

  labels = [p["label"] for p in pages]

  # Попередження про товари, що закінчуються, з переходом до перегляду залишків
  if STOCK_PAGE_LABEL in labels:
    try:
      low, out = get_low_stock_count(LOW_STOCK_THRESHOLD)
      if low:
        st.sidebar.warning(
            f"⚠️ Закінчуються: **{low}** позицій"
            + (f" (немає в наявності: {out})" if out else "")
        )
        st.sidebar.button(
            "🔎 Переглянути залишки",
            on_click=go_to_page,
            args=(STOCK_PAGE_LABEL,),
            use_container_width=True,
        )
    except Exception:
      pass

  st.sidebar.divider()
  st.sidebar.subheader("📌 Навігація")
  if st.session_state.get("nav_choice") not in labels:
    st.session_state.pop("nav_choice", None)
  choice = st.sidebar.radio(
      "Оберіть розділ",
      labels,
      key="nav_choice",
      label_visibility="collapsed",
  )

  st.sidebar.divider()
  if st.sidebar.button("🚪 Вийти з облікового запису", use_container_width=True):
    st.session_state["user"] = None
    st.session_state.pop("nav_choice", None)
    st.rerun()

  return next(p for p in pages if p["label"] == choice)


def main():
  # Перевірка: чи увійшов користувач у систему
  if "user" not in st.session_state or st.session_state["user"] is None:
    render_login_view()
    return

  user = st.session_state["user"]
  role = user["role"]

  # Розділи, доступні цій ролі
  available_pages = [p for p in PAGES if role in p["roles"]]
  if not available_pages:
    st.error("Для вашої ролі немає доступних розділів. Зверніться до адміністратора.")
    return

  page = render_sidebar(user, available_pages)

  if role not in page["roles"]:
    st.error("⛔ У вас немає доступу до цього розділу.")
    return

  page["render"]()


if __name__ == "__main__":
  main()