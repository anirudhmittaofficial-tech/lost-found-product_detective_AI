import streamlit as st
from db import init_db

st.set_page_config(page_title="Lost & Found Detective", page_icon="🕵️")
init_db()

st.title("🕵️ Lost & Found Detective")
st.write(
    "AI-powered Lost & Found matching assistant that tags items, scores potential matches, "
    "and generates verification questions to reunite owners with their belongings."
)

st.sidebar.title("Navigation")
page = st.sidebar.radio("Choose an action", ["Report Lost", "Report Found"])

st.subheader(page)
st.info(f"Phase 0 placeholder for **{page}**.")
