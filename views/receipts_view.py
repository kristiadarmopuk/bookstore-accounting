import streamlit as st
from modules.sales_logic import (
    get_sale_items_dataframe,
    get_sales_date_bounds,
    get_sales_list_dataframe,
)
from views.ui import apply_compact_style, page_header, render_export_buttons


def render_receipts_view():
  """Перегляд чеків. Касир бачить лише власні, адмін і аналітик - усі."""
  apply_compact_style()
  page_header("🧾 Чеки", "Історія оформлених продажів та склад кожного чека")

  user = st.session_state["user"]
  only_user_id = user["id"] if user["role"] == "cashier" else None

  first_date, last_date = get_sales_date_bounds(only_user_id)
  if first_date is None:
    st.info("Чеків поки немає.")
    return
  if only_user_id is not None:
    st.caption("Ви бачите лише чеки, оформлені вами.")

  # --- Фільтри ---
  col_a, col_b, col_c = st.columns(3)
  start_date = col_a.date_input("Початкова дата", value=first_date)
  end_date = col_b.date_input("Кінцева дата", value=last_date)
  pay_label = col_c.selectbox("Оплата", ["Усі", "Готівка", "Картка"])

  if start_date > end_date:
    st.error("Початкова дата не може бути пізніше за кінцеву.")
    return

  df = get_sales_list_dataframe(
      start_date,
      end_date,
      only_user_id=only_user_id,
      payment_type=None if pay_label == "Усі" else pay_label,
  )
  if df.empty:
    st.warning("За обраними умовами чеків немає.")
    return

  total = float(df["До сплати (грн)"].sum())
  k1, k2, k3 = st.columns(3)
  k1.metric("🧾 Чеків", len(df))
  k2.metric("💰 Загальна сума", f"{total:,.2f} грн".replace(",", " "))
  k3.metric("📊 Середній чек", f"{total / len(df):,.2f} грн".replace(",", " "))

  st.dataframe(
      df,
      use_container_width=True,
      hide_index=True,
      height=300,
      column_config={
          "Сума без знижки (грн)": st.column_config.NumberColumn(format="%.2f"),
          "До сплати (грн)": st.column_config.NumberColumn(format="%.2f"),
      },
  )

  with st.expander("📤 Експорт списку чеків"):
    render_export_buttons(
        df, "receipts", key="exp_receipts", root_name="receipts",
        row_name="receipt",
    )

  st.divider()

  # --- Склад обраного чека ---
  st.markdown("### 🔎 Склад чека")
  rows = {
      f"Чек №{r['Чек №']} - {r['Дата']} - {r['До сплати (грн)']:.2f} грн": int(
          r["Чек №"]
      )
      for _, r in df.iterrows()
  }
  label = st.selectbox("Оберіть чек", list(rows.keys()))
  sale_id = rows[label]
  head = df[df["Чек №"] == sale_id].iloc[0]

  items = get_sale_items_dataframe(sale_id, only_user_id)
  if items.empty:
    st.warning("Позицій у цьому чеку не знайдено.")
    return

  st.caption(
      f"Касир: **{head['Касир']}** | Клієнт: **{head['Клієнт']}** | Оплата:"
      f" **{head['Оплата']}** | Знижка: **{int(head['Знижка (%)'])}%**"
  )
  st.dataframe(
      items,
      use_container_width=True,
      hide_index=True,
      column_config={
          "Ціна (грн)": st.column_config.NumberColumn(format="%.2f"),
          "Сума зі знижкою (грн)": st.column_config.NumberColumn(format="%.2f"),
      },
  )
  t1, t2 = st.columns(2)
  t1.metric("Без знижки", f"{head['Сума без знижки (грн)']:.2f} грн")
  t2.metric("До сплати", f"{head['До сплати (грн)']:.2f} грн")