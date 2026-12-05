"""Scripts page: download the remediation script for all approved findings."""

import streamlit as st

from dashboard import presenters
from dashboard.context import PageContext

SCRIPT_KEY = "prepared_script"
CODE_LANGUAGE = {"sh": "bash", "py": "python"}  # syntax highlighting per script format


def render(ctx: PageContext) -> None:
    """Prepare and offer the `.sh` or `.py` script.

    Raises:
        ApiError: when the API call fails, e.g. no approved findings (shown by the error boundary).
    """
    st.caption(
        "The script covers approved findings only and is dry-run by default: it prints the commands. "
        "Set DRY_RUN=0 only after reviewing it."
    )
    script_format = st.radio("Format", presenters.SCRIPT_FORMATS, horizontal=True)
    if st.button("Generate script"):
        st.session_state[SCRIPT_KEY + script_format] = ctx.api.script(script_format)
    script = st.session_state.get(SCRIPT_KEY + script_format)
    if script is None:
        return
    label = f"Download {script.filename}"
    st.download_button(label, script.content, script.filename, script.media_type, on_click="ignore")
    st.code(script.content.decode("utf-8"), language=CODE_LANGUAGE[script_format])
