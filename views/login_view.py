import streamlit as st
from modules.auth_logic import authenticate_user
from views.ui import apply_compact_style, page_header


def render_login_view():
  """Відображає форму авторизації та обробляє вхід користувача в систему."""
  apply_compact_style()
  page_header(
      "🔐 Авторизація у системі",
      "Будь ласка, увійдіть у свій обліковий запис для продовження",
  )

  with st.form("login_form"):
    username = st.text_input("Логін")
    password = st.text_input("Пароль", type="password")
    submit_button = st.form_submit_button("Увійти")

    if submit_button:
      if not username.strip() or not password.strip():
        st.error("Будь ласка, заповніть усі поля!")
        return

      user = authenticate_user(username, password)

      if user:
        st.session_state["user"] = user
        st.success(
            f"Вітаємо, {user['username']}! Роль у системі:"
            f" **{user['role'].upper()}**"
        )
        st.rerun()
      else:
        st.error("Невірний логін або пароль!")