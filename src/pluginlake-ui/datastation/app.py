"""Datastation dashboard — Streamlit entrypoint.

Run with: streamlit run dashboard/datastation/app.py
"""

from datetime import UTC, datetime

import streamlit as st
from client import get_client
from components.links import sidebar_links
from components.status import api_status_badge

from config import get_settings


def configure_page() -> None:
    settings = get_settings()
    st.set_page_config(
        page_title=settings.page_title,
        page_icon=settings.page_icon,
        layout="wide",
        initial_sidebar_state="expanded",
    )
    if settings.logo_path.is_file():
        st.logo(str(settings.logo_path))


def render_sidebar() -> None:
    settings = get_settings()
    st.sidebar.title("Console")
    st.sidebar.subheader(settings.datastation_name)
    st.sidebar.caption(f"datastation ID: {settings.datastation_id}")

    if "last_refreshed" not in st.session_state:
        st.session_state.last_refreshed = datetime.now(UTC)

    if st.sidebar.button("Refresh", icon=":material/refresh:", width="stretch"):
        st.cache_data.clear()
        st.session_state.last_refreshed = datetime.now(UTC)
        st.rerun()

    st.sidebar.caption(f"Last updated: {st.session_state.last_refreshed:%H:%M:%S}")
    with st.sidebar:
        api_status_badge(get_client())
        sidebar_links(settings)
    st.sidebar.divider()
    if settings.logo_path.is_file():
        st.sidebar.image(str(settings.logo_path), width=100, alt="PLUGIN")


configure_page()
st.markdown(
    """
    <style>
    [data-baseweb="select"], [data-baseweb="select"] * { cursor: pointer !important; }
    </style>
    """,
    unsafe_allow_html=True,
)

# --- Navigation ---------------------------------------------------------------

pages = [
    st.Page("pages/0_Introductie.py", title="Introductie", icon=":material/info:", default=True),
    st.Page("pages/1_Overview.py", title="Overview", icon=":material/dashboard:"),
    st.Page("pages/1_Data_Catalog.py", title="Data Catalog", icon=":material/table_chart:"),
    st.Page("pages/2_Pipelines.py", title="Pipelines", icon=":material/account_tree:"),
    st.Page("pages/2_OMOP_Statistics.py", title="OMOP", icon=":material/analytics:"),
    st.Page("pages/4_FHIR.py", title="FHIR", icon=":material/medical_services:"),
    st.Page("pages/5_Data_Ingestion.py", title="Upload Data", icon=":material/upload:"),
]

pg = st.navigation(pages, position="top")
render_sidebar()
pg.run()
