"""Rules page: turn rules on or off and change their thresholds; applied from the next analysis run."""

from collections.abc import Mapping
from itertools import cycle
from typing import Any

import streamlit as st

from dashboard import presenters
from dashboard.context import PageContext

FLASH_KEY = "rules_flash"  # message shown after the rerun that follows a save or reset
PARAM_COLUMNS = 3  # layout: parameter inputs per row

type Item = Mapping[str, Any]  # reason: one rule as returned by the API


def _number(column: Any, param: Item, names: Mapping[str, str], key: str) -> float:  # reason: st column
    """A number input bounded like the API (an exclusive integer minimum becomes minimum + 1)."""
    label = presenters.label(param["name"], names)
    help_text = f"Default {presenters.number(param['default'], param['is_integer'])}"
    minimum, maximum = param["minimum"], param["maximum"]
    if param["is_integer"]:
        low = None if minimum is None else int(minimum) + int(param["is_minimum_exclusive"])
        high = None if maximum is None else int(maximum)
        return float(column.number_input(label, low, high, int(param["value"]), step=1, key=key, help=help_text))
    return float(column.number_input(label, minimum, maximum, float(param["value"]), key=key, help=help_text))


def _form(ctx: PageContext, item: Item) -> tuple[bool, dict[str, float], bool]:
    """The rule's inputs; returns enabled, parameter values and whether Save was clicked."""
    rule_id = item["rule_id"]
    with st.form(f"rule_{rule_id}", border=False):
        is_enabled = st.toggle("Enabled", value=item["is_enabled"], key=f"enabled_{rule_id}")
        params = {
            param["name"]: _number(column, param, ctx.settings.labels.params, f"param_{rule_id}_{param['name']}")
            for column, param in zip(cycle(st.columns(PARAM_COLUMNS)), item["params"], strict=False)
        }
        is_saved = st.form_submit_button("Save", type="primary", disabled=not ctx.actor)
    return is_enabled, params, is_saved


def _done(message: str) -> None:
    st.session_state[FLASH_KEY] = message
    st.rerun()


def _rule(ctx: PageContext, item: Item) -> None:
    rule_id = item["rule_id"]
    name = presenters.label(rule_id, ctx.settings.labels.rules)
    with st.container(border=True):
        st.markdown(f"**{name}** {presenters.rule_badge(item)}")
        st.caption(presenters.rule_caption(item))
        is_enabled, params, is_saved = _form(ctx, item)
        is_customized = item["updated_by"] is not None
        if st.button("Reset to defaults", key=f"reset_{rule_id}", disabled=not (ctx.actor and is_customized)):
            ctx.rules.reset_rule(rule_id)
            _done(f"{name} is back to its configured defaults. Run the analysis to apply it.")
    if is_saved:
        ctx.rules.save_rule(rule_id, is_enabled, params, ctx.actor)
        _done(f"{name} saved. Run the analysis to apply it.")


def _apply(ctx: PageContext) -> None:
    st.subheader("Apply")
    st.caption("New and refreshed findings follow the saved rules. Existing findings and their reviews are kept.")
    if st.button("Run analysis", key="rules_run_analysis"):
        st.success(presenters.analysis_summary(ctx.data.run_analysis()))


def render(ctx: PageContext) -> None:
    """Render one card per rule with its on/off switch and thresholds, then the analysis button.

    Raises:
        ApiError: when an API call fails (shown by the app's error boundary).
    """
    if flash := st.session_state.pop(FLASH_KEY, None):
        st.success(flash)
    if not ctx.actor:
        st.warning("Enter your name under **Acting as** in the sidebar to change rules.")
    for item in ctx.rules.list_rules()["items"]:
        _rule(ctx, item)
    _apply(ctx)
