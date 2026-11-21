import pytest
import streamlit as st

import database


@pytest.fixture
def db(tmp_path, monkeypatch):
  monkeypatch.setattr(database, "DB_NAME", str(tmp_path / "test.db"))
  st.cache_resource.clear()
  database.init_db()
  return database