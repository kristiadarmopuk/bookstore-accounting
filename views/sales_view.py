import re
import streamlit as st
from modules.inventory_logic import get_books_dataframe
from modules.sales_logic import (
    add_customer,
    get_customer_by_phone,
    process_sale,
)
from views.ui import apply_compact_style, page_header


def render_sales_view():
  """Відображає компактне та функціональне робоче місце касира."""

  apply_compact_style()

  # Прапорець очищення телефону після продажу
  if st.session_state.get("clear_phone_flag", False):
    st.session_state["phone_input_field"] = "+380"
    st.session_state["customer_phone"] = "+380"
    st.session_state["clear_phone_flag"] = False

  page_header(
      "🛒 Робоче місце касира",
      "Формування чека, редагування кошика та облік оплат",
  )

  if "sale_success_msg" in st.session_state:
    st.success(st.session_state["sale_success_msg"])
    del st.session_state["sale_success_msg"]

  if "cart" not in st.session_state:
    st.session_state["cart"] = []

  if "customer_phone" not in st.session_state:
    st.session_state["customer_phone"] = "+380"

  df_books = get_books_dataframe()
  if df_books.empty:
    st.warning("У каталозі немає жодної книги.")
    return

  book_options = {}
  for _, row in df_books.iterrows():
    label = (
        f"{row['Назва']} (Ціна: {row['Ціна']} грн | Залишок:"
        f" {row['Залишок']} шт.)"
    )
    book_options[label] = row["ID"]

  # 1. Верхня панель вибору товару
  col_b, col_q, col_btn = st.columns([3, 1, 1], vertical_alignment="bottom")

  with col_b:
    st.markdown("**Оберіть книгу з каталогу**")
    selected_book_label = st.selectbox(
        "Книга", list(book_options.keys()), label_visibility="collapsed"
    )
    selected_book_id = book_options[selected_book_label]
    book_row = df_books[df_books["ID"] == selected_book_id].iloc[0]
    max_stock = int(book_row["Залишок"])
    book_price = float(book_row["Ціна"])

  with col_q:
    st.markdown("**Кількість**")
    quantity = st.number_input(
        "Кількість",
        min_value=1,
        max_value=max(1, max_stock),
        value=1,
        label_visibility="collapsed",
    )

  with col_btn:
    if st.button("➕ Додати", use_container_width=True, type="secondary"):
      if max_stock <= 0:
        st.error("Немає на складі!")
      else:
        item_exists = False
        for item in st.session_state["cart"]:
          if item["book_id"] == selected_book_id:
            if item["quantity"] + quantity > max_stock:
              st.error("Перевищує доступний залишок на складі!")
              item_exists = True
              break
            item["quantity"] += quantity
            item_exists = True
            break
        if not item_exists:
          st.session_state["cart"].append({
              "book_id": selected_book_id,
              "title": book_row["Назва"],
              "unit_price": book_price,
              "quantity": quantity,
              "max_stock": max_stock,
          })
        st.toast("Товар додано до кошика!", icon="✅")
        st.rerun()

  st.divider()

  # 2. Основні блоки: Кошик та Оплата в 2 колонки
  col_left, col_right = st.columns([3, 2])

  with col_left:
    st.markdown("### 📦 Кошик чека")

    if st.session_state["cart"]:
      h_col1, h_col2, h_col3, h_col4, h_col5 = st.columns([3, 1.5, 1.8, 1.8, 0.8])
      h_col1.caption("**Назва**")
      h_col2.caption("**Ціна**")
      h_col3.caption("**Кількість**")
      h_col4.caption("**Сума**")
      h_col5.caption("**Дія**")

      items_to_remove = []

      for idx, item in enumerate(st.session_state["cart"]):
        c1, c2, c3, c4, c5 = st.columns(
            [3, 1.5, 1.8, 1.8, 0.8], vertical_alignment="center"
        )

        c1.write(f"**{item['title']}**")
        c2.write(f"{item['unit_price']:.1f} грн")

        new_qty = c3.number_input(
            f"qty_{idx}",
            min_value=1,
            max_value=max(1, item["max_stock"]),
            value=item["quantity"],
            key=f"cart_qty_{idx}_{item['book_id']}",
            label_visibility="collapsed",
        )
        item["quantity"] = new_qty

        item_total = item["unit_price"] * item["quantity"]
        c4.write(f"**{item_total:.1f} грн**")

        if c5.button("❌", key=f"del_{idx}", help="Видалити з кошика"):
          items_to_remove.append(idx)

      if items_to_remove:
        for idx in sorted(items_to_remove, reverse=True):
          st.session_state["cart"].pop(idx)
        st.rerun()

      st.markdown("")
      if st.button("🗑️ Очистити весь кошик", use_container_width=True):
        st.session_state["cart"] = []
        st.rerun()
    else:
      st.info("Кошик порожній. Оберіть книги вище та натисніть «Додати».")

  with col_right:
    st.markdown("### 👤 Клієнт та Оплата")

    default_val = st.session_state.get("customer_phone", "+380")
    if not default_val.startswith("+380"):
      default_val = "+380"

    phone_input = st.text_input(
        "Телефон клієнта",
        value=default_val,
        placeholder="+380XXXXXXXXX",
        key="phone_input_field",
    )
    st.session_state["customer_phone"] = phone_input

    customer_id = None
    discount_percent = 0

    phone_cleaned = phone_input.strip()
    is_valid_format = False

    if phone_cleaned == "+380":
      is_valid_format = True
    else:
      if re.fullmatch(r"\+380\d{9}", phone_cleaned):
        is_valid_format = True

    if not is_valid_format:
      st.error(
          "⚠️ Невірний формат номера! Формат має бути: +380 і ще 9 цифр (напр."
          " +380671112233)"
      )
    elif phone_cleaned != "+380":
      customer = get_customer_by_phone(phone_cleaned)
      if customer:
        customer_id = customer["id"]
        discount_percent = customer["discount_percent"]
        st.success(
            f"Клієнт: **{customer['full_name']}** | Знижка:"
            f" **{discount_percent}%**"
        )
      else:
        st.warning("Клієнта не знайдено (можлива швидка реєстрація).")
        with st.expander("📝 Зареєструвати нового клієнта"):
          new_name = st.text_input("ПІБ клієнта")
          new_discount = st.slider("Знижка (%)", 0, 5, 5)
          if st.button("Зберегти клієнта"):
            success, msg, new_id = add_customer(
                new_name, phone_cleaned, int(new_discount)
            )
            if success:
              st.success(msg)
              customer_id = new_id
              st.rerun()
            else:
              st.error(msg)

    payment_type = st.radio(
        "Тип оплати", options=["Готівка", "Картка"], horizontal=True
    )

  st.divider()

  # 3. Підсумковий блок і розрахунок
  subtotal = sum(
      item["unit_price"] * item["quantity"] for item in st.session_state["cart"]
  )
  final_total = subtotal * (1 - discount_percent / 100)

  col_res1, col_res2 = st.columns([2, 1], vertical_alignment="center")
  with col_res1:
    st.markdown(f"### Сума до сплати: **{final_total:.2f} грн**")
    if discount_percent > 0:
      st.caption(
          f"Без знижки: {subtotal:.2f} грн (Знижка лояльності:"
          f" {discount_percent}%)"
      )

  with col_res2:
    current_user_id = st.session_state["user"]["id"]
    if st.button(
        "✅ Підтвердити продаж", type="primary", use_container_width=True
    ):
      if not st.session_state["cart"]:
        st.error("Кошик порожній!")
      elif not is_valid_format:
        st.error(
            "Неможливо оформити продаж: виправте помилку в номері телефону!"
        )
      else:
        success, message = process_sale(
            cart_items=st.session_state["cart"],
            user_id=current_user_id,
            customer_id=customer_id,
            payment_type=payment_type,
        )
        if success:
          st.session_state["sale_success_msg"] = f"🎉 {message}"
          st.session_state["cart"] = []
          st.session_state["clear_phone_flag"] = True
          st.rerun()
        else:
          st.error(message)