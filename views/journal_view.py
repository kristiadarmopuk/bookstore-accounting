import streamlit as st
from modules.inventory_logic import get_books_dataframe
from modules.stock_logic import (
    MOVEMENT_LABELS,
    get_import_log_dataframe,
    get_stock_movements_dataframe,
)
from views.ui import (
    apply_compact_style,
    page_header,
    render_export_buttons,
    tab_selector,
)

PERIODS = {"Увесь час": None, "Останні 7 днів": 7, "Останні 30 днів": 30}


def _book_filter(df_books, key: str):
  """Вибір книги (або «Усі книги») - повертає ID чи None."""
  options = {"Усі книги": None}
  for _, r in df_books.iterrows():
    options[f"{r['Назва']} (ID {r['ID']})"] = int(r["ID"])
  label = st.selectbox("📚 Книга", list(options.keys()), key=key)
  return options[label]


def _render_movements(df_books):
  col_b, col_t, col_p = st.columns(3)
  with col_b:
    book_id = _book_filter(df_books, "journal_book")
  with col_t:
    type_options = {"Усі типи": None}
    type_options.update({v: k for k, v in MOVEMENT_LABELS.items()})
    type_label = st.selectbox("🔖 Тип операції", list(type_options.keys()))
  with col_p:
    period_label = st.selectbox("🗓️ Період", list(PERIODS.keys()))

  df = get_stock_movements_dataframe(
      book_id=book_id,
      movement_type=type_options[type_label],
      days=PERIODS[period_label],
  )
  if df.empty:
    st.info("За обраними умовами записів у журналі немає.")
    return

  incoming = int(df.loc[df["Зміна (шт.)"] > 0, "Зміна (шт.)"].sum())
  outgoing = int(-df.loc[df["Зміна (шт.)"] < 0, "Зміна (шт.)"].sum())
  k1, k2, k3 = st.columns(3)
  k1.metric("🧾 Записів", len(df))
  k2.metric("➕ Надійшло", f"{incoming} шт.")
  k3.metric("➖ Вибуло", f"{outgoing} шт.")

  st.dataframe(
      df,
      use_container_width=True,
      hide_index=True,
      height=420,
      column_config={
          "Зміна (шт.)": st.column_config.NumberColumn(format="%+d"),
      },
  )
  if "Залишок після операції" in df.columns:
    st.caption(
        "Останній (найновіший) рядок стовпця «Залишок після операції»"
        " дорівнює поточному залишку книги на складі."
    )

  with st.expander("📤 Експорт журналу"):
    render_export_buttons(
        df, "stock_movements", key="exp_journal", root_name="movements",
        row_name="movement",
    )


def _render_import_log():
  """Метадані ETL: історія імпортів каталогу та накладних із файлів."""
  df = get_import_log_dataframe()
  if df.empty:
    st.info(
        "Імпортів ще не було. Запис з'являється автоматично після кожного"
        " завантаження файлу з каталогом чи накладною."
    )
    return

  n_ok = int((df["Статус"] == "✅ Успішно").sum())
  k1, k2, k3 = st.columns(3)
  k1.metric("📥 Імпортів", len(df))
  k2.metric("✅ Успішних", n_ok)
  k3.metric("❌ Невдалих", len(df) - n_ok)

  st.dataframe(df, use_container_width=True, hide_index=True, height=420)
  with st.expander("📤 Експорт журналу імпорту"):
    render_export_buttons(
        df, "import_log", key="exp_import_log", root_name="imports",
        row_name="import",
    )


def render_journal_view():
  """Журнал руху товару та журнал імпорту (читання, без змін у БД)."""
  apply_compact_style()
  page_header(
      "📒 Журнал руху товару",
      "Усі зміни залишків, а також імпорти файлів, які система"
      " фіксує автоматично",
  )

  df_books = get_books_dataframe()
  if df_books.empty:
    st.info("Каталог порожній.")
    return

  labels = ["📦 Рух залишків", "📥 Журнал імпорту"]
  section = tab_selector(labels, "journal_section")
  if section == labels[0]:
    _render_movements(df_books)
  else:
    _render_import_log()