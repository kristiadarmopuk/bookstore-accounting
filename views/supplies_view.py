import datetime
import pandas as pd
import streamlit as st
from database import get_connection
from modules.inventory_logic import (
    get_authors_dataframe,
    get_books_dataframe,
    get_publishers_dataframe,
)
from modules.files_logic import file_format_of, read_table_file
from modules.supplies_logic import (
    get_supplies_dataframe,
    get_supply_items_dataframe,
    prepare_supply_import,
    process_supply,
    process_supply_import,
    supply_import_template_csv,
)
from views.ui import (
    apply_compact_style,
    page_header,
    render_export_buttons,
    tab_selector,
)


def _render_import_tab(df_publishers: pd.DataFrame):
  """Імпорт накладної з файлу: попередній перегляд і проведення поставки."""
  st.subheader("📥 Імпорт накладної з файлу")
  st.caption(
      "Накладна надходить від одного видавництва. Книги, яких ще немає в базі,"
      " будуть створені автоматично (разом з новими авторами)."
  )

  if df_publishers.empty:
    st.warning("Спершу додайте хоча б одне видавництво в каталозі!")
    return

  pub_map = {r["Назва"]: r["ID"] for _, r in df_publishers.iterrows()}
  pub_name = st.selectbox(
      "🏢 Видавництво-постачальник*", list(pub_map.keys()), key="imp_pub"
  )
  publisher_id = pub_map[pub_name]

  ver = st.session_state.get("imp_ver", 0)
  col_up, col_tpl = st.columns([3, 1], vertical_alignment="bottom")
  uploaded = col_up.file_uploader(
      "Файл накладної (CSV, JSON або XML)",
      type=["csv", "json", "xml"],
      key=f"imp_file_{ver}",
  )
  col_tpl.download_button(
      "⬇️ Шаблон (CSV)",
      data=supply_import_template_csv(),
      file_name="supply_template.csv",
      mime="text/csv",
      use_container_width=True,
  )

  if uploaded is None:
    st.info(
        "Завантажте файл накладної. Потрібні лише 4 стовпці: **title**"
        " (назва), **author** (автор), **quantity** (кількість),"
        " **purchase_price** (закупівельна ціна). Чи є книга й автор у базі -"
        " програма визначить сама, а жанр, рік і ціну продажу нових книг можна"
        " буде доповнити в таблиці перегляду."
    )
    return

  try:
    raw = read_table_file(uploaded)
  except Exception as ex:
    st.error(f"Не вдалося прочитати файл: {ex}")
    return

  prepared, err = prepare_supply_import(raw, int(publisher_id))
  if prepared is None:
    st.error(err)
    return
  if prepared.empty:
    st.warning("Файл не містить жодного рядка.")
    return

  ok_rows = prepared[prepared["status"] != "error"]
  n_err = int((prepared["status"] == "error").sum())
  n_new = int((prepared["status"] == "new").sum())
  n_auth = int(prepared["new_author"].sum())
  total = float((ok_rows["quantity"] * ok_rows["purchase_price"]).sum())

  m1, m2, m3, m4, m5 = st.columns(5)
  m1.metric("📄 Рядків у файлі", len(prepared))
  m2.metric("📚 Нових книг", n_new)
  m3.metric("✍️ Нових авторів", n_auth)
  m4.metric("⚠️ З помилками", n_err)
  m5.metric("💰 Сума накладної", f"{total:,.2f} грн".replace(",", " "))

  labels = {
      "existing": "🟢 Є в базі",
      "new": "🆕 Нова книга",
      "error": "🔴 Помилка",
  }
  view = prepared.copy()
  view.insert(0, "Статус", view["status"].map(labels))
  view = view.rename(columns={
      "line": "Рядок",
      "title": "Назва",
      "author": "Автор",
      "quantity": "Кількість",
      "purchase_price": "Закупівельна ціна",
      "sell_price": "Ціна продажу",
      "genre": "Жанр",
      "year": "Рік",
      "message": "Примітка",
  })[[
      "Статус",
      "Рядок",
      "Назва",
      "Автор",
      "Кількість",
      "Закупівельна ціна",
      "Ціна продажу",
      "Жанр",
      "Рік",
      "Примітка",
  ]]

  if n_err:
    st.error(
        "У файлі є помилки. Накладну не можна провести, доки вони не"
        " виправлені: виправте файл і завантажте його знову."
    )
    st.dataframe(view, use_container_width=True, hide_index=True)
    return

  st.caption(
      "Для рядків **🆕 Нова книга** доповніть жанр і рік та за потреби змініть"
      " ціну продажу прямо в таблиці. Для книг, що вже є в базі, ці поля не"
      " використовуються."
  )
  edited = st.data_editor(
      view,
      use_container_width=True,
      hide_index=True,
      disabled=[
          "Статус",
          "Рядок",
          "Назва",
          "Автор",
          "Кількість",
          "Закупівельна ціна",
          "Примітка",
      ],
      column_config={
          "Рік": st.column_config.NumberColumn(
              format="%d",
              min_value=1000,
              max_value=datetime.date.today().year + 1,
              step=1,
          ),
          "Ціна продажу": st.column_config.NumberColumn(
              format="%.2f", min_value=0.0
          ),
          "Закупівельна ціна": st.column_config.NumberColumn(format="%.2f"),
      },
      key=f"imp_editor_{publisher_id}_{uploaded.name}_{uploaded.size}",
  )

  final = prepared.copy()
  new_mask = final["status"] == "new"
  final.loc[new_mask, "sell_price"] = edited.loc[new_mask, "Ціна продажу"]
  final.loc[new_mask, "genre"] = edited.loc[new_mask, "Жанр"].fillna("")
  final.loc[new_mask, "year"] = edited.loc[new_mask, "Рік"]

  if st.button(
      "💾 Провести накладну", type="primary", use_container_width=True
  ):
    user_id = st.session_state["user"]["id"]
    ok, msg = process_supply_import(
        final,
        int(publisher_id),
        user_id,
        file_name=uploaded.name,
        file_format=file_format_of(uploaded),
    )
    if ok:
      st.session_state["imp_ver"] = ver + 1 
      st.session_state["supply_success_msg"] = f"✅ {msg}"
      st.toast("Поставку проведено успішно!", icon="✅")
      st.rerun()
    else:
      st.error(msg)


def render_supplies_view():
  """Відображає розділ управління поставками з миттєвим створенням авторів і книг у БД."""

  apply_compact_style()

  if "supply_success_msg" in st.session_state:
    st.success(st.session_state["supply_success_msg"])
    del st.session_state["supply_success_msg"]

  if "current_supply_items" not in st.session_state:
    st.session_state["current_supply_items"] = []

  if st.session_state.get("clear_inputs_flag", False):
    st.session_state["input_nb_title"] = ""
    st.session_state["input_nb_genre"] = "Художня література"
    st.session_state["input_nb_sprice"] = 250.0
    st.session_state["input_nb_year"] = datetime.datetime.now().year
    st.session_state["input_nb_qty"] = 10
    st.session_state["input_nb_pprice"] = 150.0
    st.session_state["input_chk_new_author"] = False
    st.session_state["input_na_fname"] = ""
    st.session_state["input_na_lname"] = ""
    st.session_state["input_na_country"] = "Україна"
    st.session_state["clear_inputs_flag"] = False

  defaults = {
      "input_nb_title": "",
      "input_nb_genre": "Художня література",
      "input_nb_sprice": 250.0,
      "input_nb_year": datetime.datetime.now().year,
      "input_nb_qty": 10,
      "input_nb_pprice": 150.0,
      "input_chk_new_author": False,
      "input_na_fname": "",
      "input_na_lname": "",
      "input_na_country": "Україна",
  }
  for key, val in defaults.items():
    if key not in st.session_state:
      st.session_state[key] = val

  page_header(
      "📦 Поставки товарів та Надходження",
      "Оформлення накладних, реєстр поставок та їх деталі",
  )

  df_supplies = get_supplies_dataframe()
  df_publishers = get_publishers_dataframe()
  df_books = get_books_dataframe()
  df_authors = get_authors_dataframe()

  sup_labels = [
      "➕ Оформити нову поставку",
      "📥 Імпорт накладної",
      "📜 Історія поставок",
  ]
  sup_section = tab_selector(sup_labels, "sup_section")

  if sup_section == sup_labels[0]:
    st.subheader("📝 Створення нової накладної поставки")

    if df_publishers.empty:
      st.warning("Спершу додайте хоча б одне видавництво в каталозі!")
    elif df_authors.empty:
      st.warning("Спершу додайте хоча б одного автора в каталозі!")
    else:
      pub_map = {r["Назва"]: r["ID"] for _, r in df_publishers.iterrows()}
      selected_pub_name = st.selectbox(
          "🏢 Видавництво-постачальник*", list(pub_map.keys())
      )
      publisher_id = pub_map[selected_pub_name]

      st.markdown("---")
      st.markdown(
          f"##### ➕ Додати позицію до накладної від: `{selected_pub_name}`"
      )

      book_type = st.radio(
          "Тип книги:",
          [
              f"📚 Існуюча книга видавництва '{selected_pub_name}'",
              "✨ Абсолютно нова книга цього видавництва",
          ],
          horizontal=True,
      )

      df_books_fresh = get_books_dataframe()
      df_books_filtered = (
          df_books_fresh[df_books_fresh["Видавництво"] == selected_pub_name]
          if not df_books_fresh.empty
          else pd.DataFrame()
      )

      if book_type.startswith("📚"):
        if df_books_filtered.empty:
          st.info(
              f"У каталозі немає книг видавництва '{selected_pub_name}'."
              " Оберіть 'Абсолютно нова книга'!"
          )
        else:
          book_map = {
              f"{r['Назва']} (Автор: {r['Автор']})": r["ID"]
              for _, r in df_books_filtered.iterrows()
          }

          c1, c2, c3 = st.columns([3, 1.5, 1.5])
          sel_b_label = c1.selectbox(
              "Книга*", list(book_map.keys()), key="input_ex_book"
          )
          ex_qty = c2.number_input(
              "Кількість (шт)*", min_value=1, value=10, key="input_ex_qty"
          )
          ex_price = c3.number_input(
              "Закупівельна ціна (грн)*",
              min_value=0.0,
              value=150.0,
              key="input_ex_price",
          )

          if st.button(
              "➕ Додати існуючу книгу в накладну", use_container_width=True
          ):
            b_id = book_map[sel_b_label]
            b_title = sel_b_label.split(" (Автор:")[0]

            st.session_state["current_supply_items"].append({
                "book_id": b_id,
                "title": b_title,
                "quantity": int(ex_qty),
                "purchase_price": float(ex_price),
            })
            st.toast(f"Додано: {b_title}", icon="📥")
            st.rerun()

      else:
        nb_col1, nb_col2 = st.columns(2)
        with nb_col1:
          nb_title = st.text_input("Назва нової книги*", key="input_nb_title")
          nb_genre = st.text_input("Жанр", key="input_nb_genre")
        with nb_col2:
          nb_sell_price = st.number_input(
              "Ціна продажу в магазині (грн)*",
              min_value=0.0,
              key="input_nb_sprice",
          )
          nb_year = st.number_input(
              "Рік видання",
              min_value=1800,
              max_value=datetime.datetime.now().year,
              key="input_nb_year",
          )

        st.markdown("##### ✍️ Вибір автора нової книги:")
        is_new_author = st.checkbox(
            "➕ Цього автора немає в базі (створити нового)",
            key="input_chk_new_author",
        )

        df_authors_fresh = get_authors_dataframe()
        author_map_fresh = {
            f"{r['Ім\'я']} {r['Прізвище']}": r["ID"]
            for _, r in df_authors_fresh.iterrows()
        }

        if is_new_author:
          ac1, ac2, ac3 = st.columns(3)
          na_fname = ac1.text_input("Ім'я автора*", key="input_na_fname")
          na_lname = ac2.text_input("Прізвище автора*", key="input_na_lname")
          na_country = ac3.text_input("Країна автора", key="input_na_country")
        else:
          nb_author_label = st.selectbox(
              "Існуючий автор*",
              list(author_map_fresh.keys()),
              key="input_nb_author_select",
          )

        st.markdown("---")
        nb_col3, nb_col4 = st.columns(2)
        nb_qty = nb_col3.number_input(
            "Прибула кількість (шт)*", min_value=1, key="input_nb_qty"
        )
        nb_purchase_price = nb_col4.number_input(
            "Закупівельна ціна (грн)*", min_value=0.0, key="input_nb_pprice"
        )

        if st.button(
            "✨ Зареєструвати автора/книгу та додати в накладну",
            use_container_width=True,
        ):
          if not nb_title.strip():
            st.error("Назва книги не може бути порожньою!")
          elif is_new_author and (
              not na_fname.strip() or not na_lname.strip()
          ):
            st.error("Ім'я та прізвище нового автора обов'язкові!")
          else:
            conn_db = get_connection()
            cur_db = conn_db.cursor()
            try:
              cur_db.execute("BEGIN TRANSACTION;")

              # 1. Якщо автор новий — створюємо його в БД
              if is_new_author:
                cur_db.execute(
                    """
                                    INSERT INTO authors (first_name, last_name, country)
                                    VALUES (?, ?, ?)
                                """,
                    (
                        na_fname.strip(),
                        na_lname.strip(),
                        na_country.strip(),
                    ),
                )
                author_id = cur_db.lastrowid
              else:
                author_id = author_map_fresh[nb_author_label]

              # 2. Створюємо саму книгу в БД із початковим залишком 0
              cur_db.execute(
                  """
                                INSERT INTO books (title, author_id, publisher_id, genre, price, stock_quantity, year)
                                VALUES (?, ?, ?, ?, ?, 0, ?)
                            """,
                  (
                      nb_title.strip(),
                      author_id,
                      publisher_id,
                      nb_genre,
                      float(nb_sell_price),
                      int(nb_year),
                  ),
              )
              book_id = cur_db.lastrowid

              conn_db.commit()
              conn_db.close()

              # 3. Додаємо в кошик поточної накладної вже як реальну книгу з БД
              st.session_state["current_supply_items"].append({
                  "book_id": book_id,
                  "title": nb_title.strip(),
                  "quantity": int(nb_qty),
                  "purchase_price": float(nb_purchase_price),
              })

              st.session_state["clear_inputs_flag"] = True
              st.toast(
                  f"Книгу '{nb_title.strip()}' та автора успішно зареєстровано"
                  " в БД!",
                  icon="✨",
              )
              st.rerun()

            except Exception as ex:
              conn_db.rollback()
              conn_db.close()
              st.error(f"Помилка створення запису в БД: {str(ex)}")

      st.markdown("---")
      st.subheader(
          f"📋 Редагування позицій у накладній для: `{selected_pub_name}`"
      )

      curr_items = st.session_state["current_supply_items"]

      if curr_items:
        total_sum = 0.0

        for idx, item in enumerate(curr_items):
          with st.container():
            col_item_info, col_item_qty, col_item_price, col_item_del = (
                st.columns([3, 1.5, 1.5, 0.8])
            )

            with col_item_info:
              st.markdown(f"**{idx + 1}. {item['title']}**")

            with col_item_qty:
              new_q = st.number_input(
                  "Кількість",
                  min_value=1,
                  value=int(item["quantity"]),
                  key=f"edit_q_{idx}",
              )
              curr_items[idx]["quantity"] = new_q

            with col_item_price:
              new_p = st.number_input(
                  "Ціна (грн)",
                  min_value=0.0,
                  value=float(item["purchase_price"]),
                  key=f"edit_p_{idx}",
              )
              curr_items[idx]["purchase_price"] = new_p

            subtotal = new_q * new_p
            total_sum += subtotal

            with col_item_del:
              st.markdown("<br>", unsafe_allow_html=True)
              if st.button("❌", key=f"del_item_{idx}", help="Видалити позицію"):
                st.session_state["current_supply_items"].pop(idx)
                st.rerun()

          st.divider()

        col_tot1, col_tot2 = st.columns([2, 2])
        with col_tot1:
          st.markdown(
              f"### **Разом до сплати: `{total_sum:,.2f} грн`**".replace(
                  ",", " "
              )
          )

        with col_tot2:
          btn_p1, btn_p2 = st.columns(2)
          if btn_p1.button("🗑️ Очистити накладну", use_container_width=True):
            st.session_state["current_supply_items"] = []
            st.rerun()

          if btn_p2.button(
              "💾 Провести та зберегти",
              type="primary",
              use_container_width=True,
          ):
            user_id = st.session_state["user"]["id"]
            ok, msg = process_supply(publisher_id, user_id, curr_items)

            if ok:
              st.session_state["current_supply_items"] = []
              st.session_state["supply_success_msg"] = f"✅ {msg}"
              st.toast("Поставку проведено успішно!", icon="✅")
              st.rerun()
            else:
              st.error(msg)
      else:
        st.info(
            "Накладна порожня. Додайте хоча б одну позицію за допомогою форм"
            " вище."
        )

  # 2. ВКЛАДКА: ІМПОРТ НАКЛАДНОЇ
  if sup_section == sup_labels[1]:
    _render_import_tab(df_publishers)

  # 3. ВКЛАДКА: ІСТОРІЯ ПОСТАВОК
  if sup_section == sup_labels[2]:
    st.subheader("🗓️ Фільтрація поставок за періодом")

    # Фільтр за датами
    col_f1, col_f2 = st.columns(2)
    today = datetime.date.today()
    start_of_month = today.replace(day=1)

    start_date = col_f1.date_input("Початкова дата", value=start_of_month)
    end_date = col_f2.date_input("Кінцева дата", value=today)

    if not df_supplies.empty:
      df_supplies["_date_obj"] = pd.to_datetime(
          df_supplies["Дата поставки"]
      ).dt.date
      df_filtered = df_supplies[
          (df_supplies["_date_obj"] >= start_date)
          & (df_supplies["_date_obj"] <= end_date)
      ].drop(columns=["_date_obj"])
    else:
      df_filtered = pd.DataFrame()

    st.markdown("---")
    col_h1, col_h2 = st.columns([2, 1])
    with col_h1:
      st.subheader("📋 Реєстр поставок за обраний період")
    with col_h2:
      st.markdown(
          f"<p style='text-align: right; color: gray;'>Знайдено поставок: <b>{len(df_filtered)}</b></p>",
          unsafe_allow_html=True,
      )

    if not df_filtered.empty:
      st.dataframe(
          df_filtered, use_container_width=True, hide_index=True, height=200
      )

      with st.expander("📤 Експорт реєстру поставок за період (CSV / JSON / XML)"):
        render_export_buttons(
            df_filtered,
            f"supplies_{start_date}_to_{end_date}",
            key="exp_supplies",
            root_name="supplies",
            row_name="supply",
        )

      st.divider()
      st.subheader("🔍 Перегляд деталей обраної поставки")

      supply_map = {
          f"Поставка №{r['ID']} від {r['Дата поставки']} ({r['Видавництво']})": r[
              "ID"
          ]
          for _, r in df_filtered.iterrows()
      }

      selected_s_label = st.selectbox(
          "Оберіть поставку для перегляду та експорту",
          list(supply_map.keys()),
          key="select_supply_detail",
      )
      selected_supply_id = supply_map[selected_s_label]

      df_items = get_supply_items_dataframe(selected_supply_id)
      if not df_items.empty:
        st.dataframe(
            df_items, use_container_width=True, hide_index=True, height=200
        )

        with st.expander(
            f"📤 Експорт деталей поставки №{selected_supply_id} (CSV / JSON / XML)"
        ):
          render_export_buttons(
              df_items,
              f"supply_{selected_supply_id}_details",
              key=f"exp_supply_items_{selected_supply_id}",
              root_name="supply",
              row_name="item",
          )
      else:
        st.info("У цій поставці немає позицій.")
    else:
      st.info("За обраний період поставок не знайдено.")