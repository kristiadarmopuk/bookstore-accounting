import pandas as pd
import streamlit as st
from modules.files_logic import (
    dataframe_to_csv_bytes,
    dataframe_to_json_bytes,
    dataframe_to_xml_bytes,
)

_COMPACT_CSS = """
<style>
    div.block-container {
        padding-top: 1.5rem;
        padding-bottom: 1rem;
    }
    h2 {
        margin-bottom: 0px !important;
        font-size: 1.5rem !important;
    }
    h3 {
        margin-top: 0.3rem !important;
        margin-bottom: 0.3rem !important;
        font-size: 1.1rem !important;
    }
    h4 {
        margin-top: 0.2rem !important;
        margin-bottom: 0.2rem !important;
        font-size: 0.95rem !important;
    }
    p {
        margin-bottom: 0.3rem !important;
    }
    hr {
        margin: 0.6rem 0 !important;
    }
    .stButton button {
        border-radius: 6px;
    }
</style>
"""


def apply_compact_style():
  """Єдиний компактний стиль для сторінок (однаковий на касі, складі, аналітиці)."""
  st.markdown(_COMPACT_CSS, unsafe_allow_html=True)


def page_header(title: str, subtitle: str | None = None):
  """Заголовок сторінки по центру, як на касі та в каталозі."""
  st.markdown(
      f"<h2 style='text-align: center;'>{title}</h2>", unsafe_allow_html=True
  )
  if subtitle:
    st.markdown(
        "<p style='text-align: center; color: gray; font-size: 0.9rem;'>"
        f"{subtitle}</p>",
        unsafe_allow_html=True,
    )
  st.divider()


def tab_selector(labels: list[str], key: str) -> str:
  if st.session_state.get(key) not in labels:
    st.session_state[key] = labels[0]
  return st.radio(
      "Підрозділ",
      labels,
      key=key,
      horizontal=True,
      label_visibility="collapsed",
  )


def render_export_buttons(
    df: pd.DataFrame,
    file_stem: str,
    key: str,
    root_name: str = "data",
    row_name: str = "row",
):
  if df is None or df.empty:
    st.caption("Немає даних для експорту.")
    return

  c1, c2, c3 = st.columns(3)
  c1.download_button(
      "⬇️ CSV",
      data=dataframe_to_csv_bytes(df),
      file_name=f"{file_stem}.csv",
      mime="text/csv",
      use_container_width=True,
      key=f"{key}_csv",
  )
  c2.download_button(
      "⬇️ JSON",
      data=dataframe_to_json_bytes(df),
      file_name=f"{file_stem}.json",
      mime="application/json",
      use_container_width=True,
      key=f"{key}_json",
  )
  c3.download_button(
      "⬇️ XML",
      data=dataframe_to_xml_bytes(df, root_name, row_name),
      file_name=f"{file_stem}.xml",
      mime="application/xml",
      use_container_width=True,
      key=f"{key}_xml",
  )