import streamlit as st
from modules.analytics_logic import (
    PERIODS,
    cashier_stats,
    compute_kpis,
    get_sales_date_range,
    get_sales_detail,
    group_revenue,
    sales_dynamics,
    sales_export_dataframe,
    top_books,
)
from views.ui import apply_compact_style, page_header, render_export_buttons


def render_analytics_view():
  """Аналітичний дашборд. Усі запити до БД виконує modules/analytics_logic.py."""
  apply_compact_style()
  page_header(
      "📊 Аналітичний дашборд",
      "Виторг, прибуток та структура продажів за обраний період",
  )

  first_date, last_date = get_sales_date_range()
  if first_date is None:
    st.info(
        "ℹ️ У базі даних поки немає продажів для аналітики. Оформіть кілька"
        " продажів у касі!"
    )
    return

  # ФІЛЬТР ПЕРІОДУ
  st.markdown("### 🗓️ Період")
  col_f1, col_f2, _ = st.columns([1, 1, 2])
  start_date = col_f1.date_input("Початкова дата", value=first_date)
  end_date = col_f2.date_input("Кінцева дата", value=last_date)

  if start_date > end_date:
    st.error("Початкова дата не може бути пізніше за кінцеву.")
    return

  df = get_sales_detail(start_date, end_date)
  if df.empty:
    st.warning(
        "⚠️ За обраний період немає продажів. Спробуйте змінити діапазон дат."
    )
    return

  # KPI
  st.markdown("### 📈 Ключові показники")
  kpi = compute_kpis(df)
  k1, k2, k3, k4, k5 = st.columns(5)
  k1.metric("💰 Виторг", f"{kpi['revenue']:,.2f} грн")
  k2.metric(
      "📈 Прибуток",
      f"{kpi['profit']:,.2f} грн",
      delta=f"маржа {kpi['margin']:.1f}%",
      delta_color="off",
  )
  k3.metric("🧾 Чеків", f"{kpi['checks']}")
  k4.metric("📊 Середній чек", f"{kpi['avg_check']:,.2f} грн")
  k5.metric("📦 Продано книг", f"{kpi['items_sold']} шт.")

  st.divider()

  # ДИНАМІКА
  head_l, head_r = st.columns([2, 3], vertical_alignment="center")
  head_l.markdown("### 📉 Динаміка продажів")
  period_label = head_r.radio(
      "Деталізація",
      list(PERIODS.keys()),
      index=0,
      horizontal=True,
      label_visibility="collapsed",
  )
  dynamics = sales_dynamics(df, PERIODS[period_label])
  st.line_chart(dynamics.set_index("Період"))

  st.divider()

  # ЖАНРИ ТА ВИДАВНИЦТВА
  col_c1, col_c2 = st.columns(2)

  with col_c1:
    st.markdown("### 📚 Виторг за жанрами")
    st.bar_chart(group_revenue(df, "genre", "Жанр").set_index("Жанр"))

  with col_c2:
    st.markdown("### 🏢 Виторг за видавництвами")
    st.bar_chart(
        group_revenue(df, "publisher_name", "Видавництво").set_index(
            "Видавництво"
        )
    )

  st.divider()

  # ПРОДАЖІ ЗА КАСИРАМИ
  st.markdown("### 👤 Продажі за касирами")
  staff = cashier_stats(df)
  chart_metric = st.radio(
      "Показник для графіка",
      ["Виторг (грн)", "Прибуток (грн)", "Чеків", "Продано (шт.)"],
      horizontal=True,
  )
  col_s1, col_s2 = st.columns([3, 2])
  with col_s1:
    st.dataframe(
        staff,
        use_container_width=True,
        hide_index=True,
        column_config={
            "Виторг (грн)": st.column_config.NumberColumn(format="%.2f"),
            "Прибуток (грн)": st.column_config.NumberColumn(format="%.2f"),
            "Середній чек (грн)": st.column_config.NumberColumn(format="%.2f"),
            "Частка виторгу (%)": st.column_config.ProgressColumn(
                format="%.1f%%", min_value=0, max_value=100
            ),
        },
    )
  with col_s2:
    st.bar_chart(staff.set_index("Касир")[[chart_metric]])

  st.divider()

  # ТОП КНИГ
  st.markdown("### 🏆 Топ-10 книг за виторгом")
  st.dataframe(
      top_books(df, 10),
      use_container_width=True,
      hide_index=True,
      column_config={
          "Виторг (грн)": st.column_config.NumberColumn(format="%.2f"),
          "Прибуток (грн)": st.column_config.NumberColumn(format="%.2f"),
      },
  )

  # ЕКСПОРТ
  with st.expander("📤 Експорт звіту про продажі за обраний період"):
    st.caption(
        "Кожен рядок — одна позиція чека (виторг, собівартість, прибуток)."
    )
    render_export_buttons(
        sales_export_dataframe(df),
        f"sales_report_{start_date}_{end_date}",
        key="exp_sales",
        root_name="sales",
        row_name="item",
    )