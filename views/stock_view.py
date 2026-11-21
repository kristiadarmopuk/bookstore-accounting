import streamlit as st
from modules.stock_logic import (
    LOW_STOCK_THRESHOLD,
    STATUS_LOW,
    STATUS_OK,
    STATUS_OUT,
    get_stock_status_dataframe,
)
from views.ui import apply_compact_style, page_header, render_export_buttons


def render_stock_view():
  """Огляд складських залишків: що закінчується і що замовити."""
  apply_compact_style()
  page_header(
      "📦 Залишки на складі",
      "Наявність книг, товари що закінчуються та рекомендації щодо замовлення",
  )

  col_t, col_s, col_f = st.columns([1, 2, 2], vertical_alignment="bottom")
  threshold = col_t.number_input(
      "Поріг «закінчується» (шт.)",
      min_value=1,
      max_value=100,
      value=LOW_STOCK_THRESHOLD,
  )
  search = col_s.text_input("🔍 Пошук", placeholder="За назвою або автором...")
  view_filter = col_f.radio(
      "Показати",
      ["Усі", "Закінчуються", "Немає в наявності", "Достатньо"],
      horizontal=True,
  )

  df = get_stock_status_dataframe(int(threshold))
  if df.empty:
    st.info("Каталог порожній.")
    return

  # --- Показники ---
  n_out = int((df["Статус"] == STATUS_OUT).sum())
  n_low = int((df["Статус"] == STATUS_LOW).sum())
  k1, k2, k3, k4, k5 = st.columns(5)
  k1.metric("📚 Назв у каталозі", len(df))
  k2.metric("📦 Одиниць на складі", int(df["Залишок"].sum()))
  k3.metric("💰 Вартість складу", f"{df['Вартість залишку (грн)'].sum():,.0f} грн")
  k4.metric("🟠 Закінчуються", n_low)
  k5.metric("🔴 Немає в наявності", n_out)

  st.divider()

  # --- Фільтрація ---
  shown = df.copy()
  if search.strip():
    q = search.strip().lower()
    shown = shown[
        shown["Назва"].str.lower().str.contains(q, na=False)
        | shown["Автор"].str.lower().str.contains(q, na=False)
    ]
  if view_filter == "Закінчуються":
    shown = shown[shown["Статус"] == STATUS_LOW]
  elif view_filter == "Немає в наявності":
    shown = shown[shown["Статус"] == STATUS_OUT]
  elif view_filter == "Достатньо":
    shown = shown[shown["Статус"] == STATUS_OK]

  st.markdown("### 📋 Стан складу")
  st.caption(f"Показано позицій: {len(shown)} з {len(df)}")

  table = shown[
      [
          "Статус",
          "Назва",
          "Автор",
          "Видавництво",
          "Залишок",
          "Продано за період",
          "Вистачить на (дн.)",
          "Рекомендовано замовити",
          "Ціна",
      ]
  ]
  st.dataframe(
      table,
      use_container_width=True,
      hide_index=True,
      height=380,
      column_config={
          "Залишок": st.column_config.ProgressColumn(
              "Залишок",
              min_value=0,
              max_value=int(max(df["Залишок"].max(), 1)),
              format="%d шт.",
          ),
          "Продано за період": st.column_config.NumberColumn(
              "Продано за 30 дн.", format="%d шт."
          ),
          "Ціна": st.column_config.NumberColumn("Ціна", format="%.2f грн"),
      },
  )
  st.caption(
      "«Рекомендовано замовити» — для товарів, що закінчуються: довести запас"
      f" до більшого значення з обсягу продажів за 30 днів або {int(threshold) * 2} шт."
  )

  # --- Список для замовлення ---
  to_order = df[df["Рекомендовано замовити"] > 0]
  if not to_order.empty:
    st.markdown("### 🛒 Потрібно замовити у видавництв")
    order_table = to_order[
        ["Видавництво", "Назва", "Залишок", "Рекомендовано замовити"]
    ].sort_values(["Видавництво", "Назва"])
    st.dataframe(order_table, use_container_width=True, hide_index=True)

  with st.expander("📤 Експорт залишків"):
    render_export_buttons(
        shown,
        "stock_report",
        key="exp_stock",
        root_name="stock",
        row_name="book",
    )