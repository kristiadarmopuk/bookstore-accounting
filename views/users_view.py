import streamlit as st
from modules.auth_logic import (
    delete_user,
    get_all_users,
    register_user,
    update_user,
)
from views.ui import apply_compact_style, page_header, tab_selector

ROLE_OPTIONS = ["cashier", "analyst", "admin"]
ROLE_LABELS = {
    "cashier": "Продавець (Касир)",
    "analyst": "Аналітик",
    "admin": "Адміністратор",
}


def _render_create_section():
  """Форма реєстрації нового працівника."""
  st.subheader("➕ Реєстрація нового працівника")

  with st.form("register_user_form"):
    new_username = st.text_input("Логін")
    new_password = st.text_input("Пароль", type="password")
    role_option = st.selectbox(
        "Роль у системі",
        options=ROLE_OPTIONS,
        format_func=lambda x: ROLE_LABELS[x],
    )
    submit_user = st.form_submit_button("Створити користувача")

    if submit_user:
      success, msg = register_user(new_username, new_password, role_option)
      if success:
        st.session_state["users_success_msg"] = f"✅ {msg}"
        st.rerun()
      else:
        st.error(msg)


def _render_edit_section(users: list[dict], me: dict):
  """Редагування та видалення обраного користувача."""
  st.subheader("✏️ Редагування користувача")

  ids = [u["ID"] for u in users]
  by_id = {u["ID"]: u for u in users}

  if st.session_state.get("users_edit_select") not in ids:
    st.session_state.pop("users_edit_select", None)

  uid = st.selectbox(
      "Оберіть користувача",
      ids,
      key="users_edit_select",
      format_func=lambda i: (
          f"{by_id[i]['Логін']} - {ROLE_LABELS.get(by_id[i]['Роль'], by_id[i]['Роль'])}"
      ),
  )
  user = by_id[uid]
  is_me = uid == me["id"]

  with st.form(f"edit_user_form_{uid}"):
    new_name = st.text_input("Логін", value=user["Логін"])
    role_index = (
        ROLE_OPTIONS.index(user["Роль"]) if user["Роль"] in ROLE_OPTIONS else 0
    )
    new_role = st.selectbox(
        "Роль у системі",
        options=ROLE_OPTIONS,
        index=role_index,
        format_func=lambda x: ROLE_LABELS[x],
        disabled=is_me,
    )
    new_password = st.text_input(
        "Новий пароль",
        type="password",
        placeholder="Залиште порожнім, щоб не змінювати пароль",
    )
    save = st.form_submit_button(
        "💾 Зберегти зміни", type="primary", use_container_width=True
    )

  if is_me:
    st.caption("Це ваш обліковий запис: роль змінити не можна.")

  if save:
    ok, msg = update_user(
        uid, new_name, new_role, new_password, acting_user_id=me["id"]
    )
    if ok:
      if is_me: 
        st.session_state["user"]["username"] = new_name.strip()
      st.session_state["users_success_msg"] = f"✅ {msg}"
      st.rerun()
    else:
      st.error(msg)

  st.divider()
  st.subheader("🗑️ Видалення користувача")
  if is_me:
    st.info("Власний обліковий запис видалити не можна.")
  else:
    confirm = st.checkbox(
        f"Підтверджую видалення користувача «{user['Логін']}»",
        key=f"users_del_confirm_{uid}",
    )
    if st.button(
        "❌ Видалити користувача",
        disabled=not confirm,
        key=f"users_del_btn_{uid}",
        use_container_width=True,
    ):
      ok, msg = delete_user(uid, acting_user_id=me["id"])
      if ok:
        st.session_state["users_success_msg"] = f"✅ {msg}"
        st.rerun()
      else:
        st.error(msg)
    st.caption(
        "Користувача, який вже оформлював продажі чи поставки, видалити не"
        " можна - щоб зберегти історію. Також не можна видалити останнього"
        " адміністратора."
    )


def render_users_view():
  """Управління користувачами системи (доступно тільки адміністратору)."""
  apply_compact_style()
  page_header(
      "👥 Управління користувачами та ролями",
      "Створення, редагування та видалення облікових записів працівників",
  )

  if "users_success_msg" in st.session_state:
    st.success(st.session_state.pop("users_success_msg"))

  me = st.session_state["user"]
  users = get_all_users()

  st.subheader("📋 Список усіх користувачів системи")
  if users:
    table = [
        {
            "ID": u["ID"],
            "Логін": u["Логін"],
            "Роль": ROLE_LABELS.get(u["Роль"], u["Роль"]),
        }
        for u in users
    ]
    st.dataframe(table, use_container_width=True, hide_index=True)
  else:
    st.info("У системі поки немає зареєстрованих користувачів.")

  st.divider()

  labels = ["➕ Новий працівник", "✏️ Редагування та видалення"]
  section = tab_selector(labels, "users_section")

  if section == labels[0]:
    _render_create_section()
  elif users:
    _render_edit_section(users, me)
  else:
    st.info("Немає користувачів для редагування.")