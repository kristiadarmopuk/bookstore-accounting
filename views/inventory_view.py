import datetime

import pandas as pd
import streamlit as st
from modules.files_logic import (
    books_import_template_csv,
    file_format_of,
    get_books_export_dataframe,
    import_books_dataframe,
    prepare_books_import,
    read_table_file,
)
from modules.inventory_logic import (
    add_author,
    add_book,
    add_publisher,
    delete_author,
    delete_book,
    delete_publisher,
    get_authors_dataframe,
    get_book_cost,
    get_books_dataframe,
    get_publishers_dataframe,
    update_author,
    update_book,
    update_publisher,
)
from views.ui import (
    apply_compact_style,
    page_header,
    render_export_buttons,
    tab_selector,
)


def _render_books_import_panel():
  """Імпорт каталогу з файлу CSV / JSON / XML з попереднім переглядом."""
  st.caption(
      "Підтримуються CSV, JSON та XML. Обов'язкові поля: **title** (назва) і"
      " **price** (ціна). Автор і видавництво вказуються назвою; якщо їх ще"
      " немає в базі — створяться автоматично. Дублікати пропускаються."
  )
  st.download_button(
      "📄 Завантажити шаблон файлу (CSV)",
      data=books_import_template_csv(),
      file_name="books_import_template.csv",
      mime="text/csv",
      key="dl_books_template",
  )
  uploaded = st.file_uploader(
      "Файл з книгами", type=["csv", "json", "xml"], key="books_import_file"
  )
  if uploaded is None:
    return

  try:
    raw = read_table_file(uploaded)
  except Exception as e:
    st.error(f"Не вдалося прочитати файл: {e}")
    return

  prepared, structure_error = prepare_books_import(raw)
  if structure_error:
    st.error(structure_error)
    return

  n_ok = int((prepared["status"] == "ok").sum())
  n_dup = int((prepared["status"] == "duplicate").sum())
  n_err = int((prepared["status"] == "error").sum())
  m1, m2, m3 = st.columns(3)
  m1.metric("✅ Буде додано", n_ok)
  m2.metric("⏭️ Дублікатів", n_dup)
  m3.metric("❌ З помилками", n_err)

  icons = {"ok": "✅", "duplicate": "⏭️", "error": "❌"}
  preview = prepared.assign(
      status=prepared["status"].map(icons) + " " + prepared["message"]
  ).drop(columns=["message", "cost_price"])
  preview.columns = [
      "Рядок", "Назва", "Автор", "Видавництво", "Жанр", "Ціна", "Залишок",
      "Рік", "Результат перевірки",
  ]
  st.dataframe(preview, use_container_width=True, hide_index=True, height=240)

  if n_ok > 0 and st.button(
      f"🚀 Імпортувати книг: {n_ok}", type="primary", key="btn_do_books_import"
  ):
    ok, msg = import_books_dataframe(
        prepared,
        user_id=st.session_state["user"]["id"],
        file_name=uploaded.name,
        file_format=file_format_of(uploaded),
    )
    if ok:
      st.session_state["inv_success_msg"] = f"✅ {msg}"
      st.rerun()
    else:
      st.error(msg)


def render_inventory_view():
  """Відображає розділ управління каталогом, складом, авторами та видавництвами."""

  apply_compact_style()

  if "inv_success_msg" in st.session_state:
    st.success(st.session_state["inv_success_msg"])
    del st.session_state["inv_success_msg"]

  page_header(
      "📚 Каталог товарів та Склад",
      "Управління книгами, авторами та видавництвами",
  )

  current_role = st.session_state["user"]["role"]

  df_books = get_books_dataframe()
  df_authors = get_authors_dataframe()
  df_publishers = get_publishers_dataframe()

  inv_labels = ["📖 Книги (Каталог)", "✍️ Автори", "🏢 Видавництва"]
  inv_section = tab_selector(inv_labels, "inv_section")

  # 1. ВКЛАДКА: КНИГИ
  if inv_section == inv_labels[0]:
    st.subheader("📋 Поточний склад книг")

    if not df_books.empty:
      f_col1, f_col2, f_col3 = st.columns([2, 1.5, 1.5])
      with f_col1:
        search_book = st.text_input(
            "🔍 Пошук",
            placeholder="За назвою або автором...",
            key="search_book_input",
        )
      with f_col2:
        genres = ["Усі жанри"] + sorted(
            [str(g) for g in df_books["Жанр"].dropna().unique() if g]
        )
        selected_genre = st.selectbox("Жанр", genres, key="filter_book_genre")
      with f_col3:
        pubs = ["Усі видавництва"] + sorted(
            [
                str(p)
                for p in df_books["Видавництво"].dropna().unique()
                if p
            ]
        )
        selected_pub = st.selectbox(
            "Видавництво", pubs, key="filter_book_pub"
        )

      filtered_books = df_books.copy()
      if search_book.strip():
        q = search_book.strip().lower()
        filtered_books = filtered_books[
            filtered_books["Назва"].str.lower().str.contains(q, na=False)
            | filtered_books["Автор"].str.lower().str.contains(q, na=False)
        ]
      if selected_genre != "Усі жанри":
        filtered_books = filtered_books[
            filtered_books["Жанр"] == selected_genre
        ]
      if selected_pub != "Усі видавництва":
        filtered_books = filtered_books[
            filtered_books["Видавництво"] == selected_pub
        ]

      st.markdown(
          f"<p style='color: gray; font-size: 0.85rem;'>Знайдено книг:"
          f" <b>{len(filtered_books)}</b> з {len(df_books)}</p>",
          unsafe_allow_html=True,
      )
      st.dataframe(
          filtered_books, use_container_width=True, hide_index=True, height=200
      )
    else:
      st.info("Каталог книг порожній.")

    with st.expander("📤 Експорт каталогу (CSV / JSON / XML)"):
      render_export_buttons(
          get_books_export_dataframe(),
          "books_catalog",
          key="exp_books",
          root_name="books",
          row_name="book",
      )

    if current_role == "admin":
      with st.expander("📥 Імпорт книг з файлу (CSV / JSON / XML)"):
        _render_books_import_panel()

    st.divider()

    if current_role == "admin":
      with st.expander("➕ Додати нову книгу до каталогу"):
        if df_authors.empty or df_publishers.empty:
          st.warning("Спочатку додайте хоча б одного автора та видавництво!")
        else:
          author_map = {
              r["Ім'я"] + " " + r["Прізвище"]: r["ID"]
              for _, r in df_authors.iterrows()
          }
          pub_map = {r["Назва"]: r["ID"] for _, r in df_publishers.iterrows()}

          with st.form("add_book_form_clean", clear_on_submit=True):
            col1, col2 = st.columns(2)
            with col1:
              b_title = st.text_input("Назва книги*")
              b_author_label = st.selectbox("Автор*", list(author_map.keys()))
              b_pub_label = st.selectbox("Видавництво*", list(pub_map.keys()))
              b_genre = st.text_input("Жанр", value="Художня література")

            with col2:
              b_price = st.number_input(
                  "Ціна (грн)*", min_value=0.0, value=250.0, step=10.0
              )
              b_cost = st.number_input(
                  "Собівартість (грн)*",
                  min_value=0.0,
                  value=150.0,
                  step=10.0,
                  help=(
                      "Закупівельна ціна одного примірника. Потрібна для"
                      " розрахунку прибутку в аналітиці."
                  ),
              )
              b_stock = st.number_input(
                  "Кількість на складі*", min_value=0, value=10, step=1
              )
              b_year = st.number_input(
                  "Рік видання",
                  min_value=1000,
                  max_value=datetime.datetime.now().year,
                  value=2023,
              )

            if st.form_submit_button("Зберегти книгу", type="primary"):
              ok, msg = add_book(
                  title=b_title,
                  author_id=author_map[b_author_label],
                  publisher_id=pub_map[b_pub_label],
                  genre=b_genre,
                  price=b_price,
                  stock=b_stock,
                  year=b_year,
                  cost_price=b_cost,
              )
              if ok:
                st.session_state["inv_success_msg"] = f"✅ {msg}"
                st.toast("Книгу успішно додано!", icon="✅")
                st.rerun()
              else:
                st.error(msg)
    else:
      st.caption("➕ Додавання та редагування записів доступне лише адміністратору.")

    if current_role == "admin" and not df_books.empty:
      with st.expander("⚙️ Редагування та видалення книг"):
        book_select_map = {
            f"ID {r['ID']}: {r['Назва']}": r["ID"]
            for _, r in df_books.iterrows()
        }
        selected_b_label = st.selectbox(
            "Оберіть книгу", list(book_select_map.keys()), key="sel_book_edit"
        )
        selected_b_id = book_select_map[selected_b_label]
        b_data = df_books[df_books["ID"] == selected_b_id].iloc[0]

        author_map = {
            r["Ім'я"] + " " + r["Прізвище"]: r["ID"]
            for _, r in df_authors.iterrows()
        }
        pub_map = {r["Назва"]: r["ID"] for _, r in df_publishers.iterrows()}

        with st.form("edit_book_form"):
          edit_col1, edit_col2 = st.columns(2)
          with edit_col1:
            e_title = st.text_input("Назва", value=str(b_data["Назва"]))

            current_author_str = str(b_data["Автор"])
            author_keys = list(author_map.keys())
            default_author_idx = (
                author_keys.index(current_author_str)
                if current_author_str in author_keys
                else 0
            )
            e_author_label = st.selectbox(
                "Автор", author_keys, index=default_author_idx
            )

            current_pub_str = str(b_data["Видавництво"])
            pub_keys = list(pub_map.keys())
            default_pub_idx = (
                pub_keys.index(current_pub_str)
                if current_pub_str in pub_keys
                else 0
            )
            e_pub_label = st.selectbox(
                "Видавництво", pub_keys, index=default_pub_idx
            )

            e_genre = st.text_input(
                "Жанр",
                value="" if pd.isna(b_data["Жанр"]) else str(b_data["Жанр"]),
            )

          with edit_col2:
            e_price = st.number_input(
                "Ціна (грн)", min_value=0.0, value=float(b_data["Ціна"])
            )
            e_cost = st.number_input(
                "Собівартість (грн)",
                min_value=0.0,
                value=get_book_cost(selected_b_id),
                step=1.0,
            )
            e_stock = st.number_input(
                "Кількість на складі",
                min_value=0,
                value=int(b_data["Залишок"]),
                help=(
                    "Зміна залишку вручну записується в журнал руху товару"
                    " як «Коригування вручну»."
                ),
            )
            e_year = st.number_input(
                "Рік",
                min_value=1000,
                value=None if pd.isna(b_data["Рік"]) else int(b_data["Рік"]),
            )

          btn_e1, btn_e2 = st.columns(2)
          save_changes = btn_e1.form_submit_button(
              "💾 Зберегти зміни", use_container_width=True
          )
          del_book_btn = btn_e2.form_submit_button(
              "❌ Видалити книгу", use_container_width=True
          )

          if save_changes:
            ok, msg = update_book(
                selected_b_id,
                e_title,
                author_map[e_author_label],
                pub_map[e_pub_label],
                e_genre,
                e_price,
                e_stock,
                e_year,
                cost_price=e_cost,
            )
            if ok:
              st.session_state["inv_success_msg"] = f"✅ {msg}"
              st.toast("Зміни успішно збережено!", icon="✅")
              st.rerun()
            else:
              st.error(msg)

          if del_book_btn:
            ok, msg = delete_book(selected_b_id)
            if ok:
              st.session_state["inv_success_msg"] = f"🗑️ {msg}"
              st.toast(msg, icon="🗑️")
              st.rerun()
            else:
              st.error(msg)

  # 2. ВКЛАДКА: АВТОРИ
  if inv_section == inv_labels[1]:
    st.subheader("✍️ Довідник авторів")

    if not df_authors.empty:
      fa_col1, fa_col2 = st.columns([2, 2])
      with fa_col1:
        search_author = st.text_input(
            "🔍 Пошук автора",
            placeholder="За ім'ям або прізвищем...",
            key="search_author_input",
        )
      with fa_col2:
        countries = ["Усі країни"] + sorted(
            [str(c) for c in df_authors["Країна"].dropna().unique() if c]
        )
        selected_country = st.selectbox(
            "Країна", countries, key="filter_author_country"
        )

      filtered_authors = df_authors.copy()
      if search_author.strip():
        q = search_author.strip().lower()
        filtered_authors = filtered_authors[
            filtered_authors["Ім'я"].str.lower().str.contains(q, na=False)
            | filtered_authors["Прізвище"].str.lower().str.contains(q, na=False)
        ]
      if selected_country != "Усі країни":
        filtered_authors = filtered_authors[
            filtered_authors["Країна"] == selected_country
        ]

      st.markdown(
          f"<p style='color: gray; font-size: 0.85rem;'>Знайдено авторів:"
          f" <b>{len(filtered_authors)}</b> з {len(df_authors)}</p>",
          unsafe_allow_html=True,
      )
      st.dataframe(
          filtered_authors, use_container_width=True, hide_index=True, height=200
      )
    else:
      st.info("Список авторів порожній.")

    with st.expander("📤 Експорт авторів (CSV / JSON / XML)"):
      render_export_buttons(
          df_authors, "authors", key="exp_authors",
          root_name="authors", row_name="author",
      )

    st.divider()

    if current_role == "admin":
      with st.expander("➕ Додати нового автора"):
        with st.form("add_author_form_clean", clear_on_submit=True):
          c_a1, c_a2, c_a3 = st.columns(3)
          a_fname = c_a1.text_input("Ім'я*")
          a_lname = c_a2.text_input("Прізвище*")
          a_country = c_a3.text_input("Країна", value="Україна")

          if st.form_submit_button("Зберегти автора", type="primary"):
            ok, msg = add_author(a_fname, a_lname, a_country)
            if ok:
              st.session_state["inv_success_msg"] = f"✅ {msg}"
              st.toast("Автора успішно додано!", icon="✅")
              st.rerun()
            else:
              st.error(msg)
    else:
      st.caption("➕ Додавання та редагування записів доступне лише адміністратору.")

    if current_role == "admin" and not df_authors.empty:
      with st.expander("⚙️ Редагування та видалення авторів"):
        a_select_map = {
            f"ID {r['ID']}: " + r["Ім'я"] + " " + r["Прізвище"]: r["ID"]
            for _, r in df_authors.iterrows()
        }
        selected_a_label = st.selectbox(
            "Оберіть автора", list(a_select_map.keys()), key="sel_author_edit"
        )
        selected_a_id = a_select_map[selected_a_label]
        a_row = df_authors[df_authors["ID"] == selected_a_id].iloc[0]

        with st.form("edit_author_form"):
          ea1, ea2, ea3 = st.columns(3)
          e_afname = ea1.text_input("Ім'я", value=str(a_row["Ім'я"]))
          e_alname = ea2.text_input("Прізвище", value=str(a_row["Прізвище"]))
          e_acountry = ea3.text_input("Країна", value=str(a_row["Країна"]))

          ab1, ab2 = st.columns(2)
          save_author_btn = ab1.form_submit_button(
              "💾 Зберегти автора", use_container_width=True
          )
          del_author_btn = ab2.form_submit_button(
              "❌ Видалити автора", use_container_width=True
          )

          if save_author_btn:
            ok, msg = update_author(
                selected_a_id, e_afname, e_alname, e_acountry
            )
            if ok:
              st.session_state["inv_success_msg"] = f"✅ {msg}"
              st.toast("Дані автора оновлено!", icon="✅")
              st.rerun()
            else:
              st.error(msg)

          if del_author_btn:
            ok, msg = delete_author(selected_a_id)
            if ok:
              st.session_state["inv_success_msg"] = f"🗑️ {msg}"
              st.toast(msg, icon="🗑️")
              st.rerun()
            else:
              st.error(msg)

  # 3. ВКЛАДКА: ВИДАВНИЦТВА
  if inv_section == inv_labels[2]:
    st.subheader("🏢 Довідник видавництв")

    if not df_publishers.empty:
      fp_col1, fp_col2 = st.columns([2, 2])
      with fp_col1:
        search_pub = st.text_input(
            "🔍 Пошук видавництва",
            placeholder="За назвою або email...",
            key="search_pub_input",
        )
      with fp_col2:
        cities = ["Усі міста"] + sorted(
            [str(ci) for ci in df_publishers["Місто"].dropna().unique() if ci]
        )
        selected_city = st.selectbox(
            "Місто", cities, key="filter_pub_city"
        )

      filtered_pubs = df_publishers.copy()
      if search_pub.strip():
        q = search_pub.strip().lower()
        filtered_pubs = filtered_pubs[
            filtered_pubs["Назва"].str.lower().str.contains(q, na=False)
            | filtered_pubs["Email"].str.lower().str.contains(q, na=False)
        ]
      if selected_city != "Усі міста":
        filtered_pubs = filtered_pubs[
            filtered_pubs["Місто"] == selected_city
        ]

      st.markdown(
          f"<p style='color: gray; font-size: 0.85rem;'>Знайдено видавництв:"
          f" <b>{len(filtered_pubs)}</b> з {len(df_publishers)}</p>",
          unsafe_allow_html=True,
      )
      st.dataframe(
          filtered_pubs, use_container_width=True, hide_index=True, height=200
      )
    else:
      st.info("Список видавництв порожній.")

    with st.expander("📤 Експорт видавництв (CSV / JSON / XML)"):
      render_export_buttons(
          df_publishers, "publishers", key="exp_publishers",
          root_name="publishers", row_name="publisher",
      )

    st.divider()

    if current_role == "admin":
      with st.expander("➕ Додати нове видавництво"):
        with st.form("add_publisher_form_clean", clear_on_submit=True):
          cp1, cp2, cp3 = st.columns(3)
          p_name = cp1.text_input("Назва видавництва*")
          p_city = cp2.text_input("Місто", value="Київ")
          p_email = cp3.text_input("Email", placeholder="info@example.com")

          if st.form_submit_button("Зберегти видавництво", type="primary"):
            ok, msg = add_publisher(p_name, p_city, p_email)
            if ok:
              st.session_state["inv_success_msg"] = f"✅ {msg}"
              st.toast("Видавництво успішно додано!", icon="✅")
              st.rerun()
            else:
              st.error(msg)
    else:
      st.caption("➕ Додавання та редагування записів доступне лише адміністратору.")

    if current_role == "admin" and not df_publishers.empty:
      with st.expander("⚙️ Редагування та видалення видавництв"):
        p_select_map = {
            f"ID {r['ID']}: {r['Назва']}": r["ID"]
            for _, r in df_publishers.iterrows()
        }
        selected_p_label = st.selectbox(
            "Оберіть видавництво", list(p_select_map.keys()), key="sel_pub_edit"
        )
        selected_p_id = p_select_map[selected_p_label]
        p_row = df_publishers[df_publishers["ID"] == selected_p_id].iloc[0]

        with st.form("edit_publisher_form"):
          ep1, ep2, ep3 = st.columns(3)
          e_pname = ep1.text_input("Назва", value=str(p_row["Назва"]))
          e_pcity = ep2.text_input("Місто", value=str(p_row["Місто"]))
          e_pemail = ep3.text_input("Email", value=str(p_row["Email"]))

          pb1, pb2 = st.columns(2)
          save_pub_btn = pb1.form_submit_button(
              "💾 Зберегти видавництво", use_container_width=True
          )
          del_pub_btn = pb2.form_submit_button(
              "❌ Видалити видавництво", use_container_width=True
          )

          if save_pub_btn:
            ok, msg = update_publisher(
                selected_p_id, e_pname, e_pcity, e_pemail
            )
            if ok:
              st.session_state["inv_success_msg"] = f"✅ {msg}"
              st.toast("Дані видавництва оновлено!", icon="✅")
              st.rerun()
            else:
              st.error(msg)

          if del_pub_btn:
            ok, msg = delete_publisher(selected_p_id)
            if ok:
              st.session_state["inv_success_msg"] = f"🗑️ {msg}"
              st.toast(msg, icon="🗑️")
              st.rerun()
            else:
              st.error(msg)