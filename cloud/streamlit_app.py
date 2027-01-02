"""ExamReady on Streamlit Community Cloud. See README.md in this folder."""

import sys
from pathlib import Path

import streamlit as st
from starlette.middleware import Middleware

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))

from examready_cloud import Website, lifespan  # noqa: E402

app = st.App(HERE / "page.py", lifespan=lifespan, middleware=[Middleware(Website)])
