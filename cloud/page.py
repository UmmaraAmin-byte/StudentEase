"""What Streamlit itself shows: the website, as large as the window."""

import os

import streamlit as st

st.set_page_config(page_title="ExamReady AI", page_icon="🎓", layout="wide")
st.html("""<style>
  header[data-testid="stHeader"], footer { display: none }
  [data-testid="stMainBlockContainer"], .stMainBlockContainer { padding: 0; max-width: none }
  iframe { position: fixed; inset: 0; width: 100vw; height: 100dvh; border: 0; z-index: 1 }
</style>""")
st.iframe(f"{os.environ.get('PATH_PREFIX', '/~/+')}/app/", height=800)
