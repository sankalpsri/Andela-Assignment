"""Overview page: the savings headline, what to do next, and where the savings are."""

from collections.abc import Mapping
from itertools import cycle
from typing import Any

import altair as alt
import streamlit as st

from dashboard import presenters
from dashboard.context import PageContext
from dashboard.presenters import Kpi
from dashboard.views import findings

# Breakdowns that are also findings filters: clicking a bar opens Findings filtered to it.
FILTER_BY_DIMENSION = {"rule": "rule", "provider": "provider"}
SELECTION = "pick"  # name of the Altair point selection
CHART_COLUMNS = 2  # layout: charts per row, so bar labels stay readable on a laptop screen
LABEL_HEADROOM = 1.2  # layout: x axis runs to 120 % of the largest bar so its value label fits


def _tiles(kpis: list[Kpi]) -> None:
    for column, kpi in zip(st.columns(len(kpis)), kpis, strict=True):
        column.metric(kpi.label, kpi.value)


def _headline(block: Mapping[str, Any], days_per_month: int) -> None:
    headline, context = presenters.savings_headline(block, days_per_month)
    st.markdown(f"## {headline}")
    st.caption(f"{context} · {presenters.period_caption(block)}")
    ratio, label = presenters.approved_progress(block)
    st.progress(ratio, text=label)


def _next_step(ctx: PageContext, counts: Mapping[str, int]) -> None:
    step = presenters.next_step(counts)
    if step is None:
        st.success("All findings are reviewed.")
        return
    message, action = st.columns([4, 1])
    message.info(step.message)
    if action.button(step.button, key="next_step", type="primary"):
        if step.status_filter:
            findings.request_filters(status=step.status_filter)
        ctx.navigate(step.page)


def _chart(data: Mapping[str, list[Any]], dimension: str) -> alt.LayerChart:
    rows = [
        {"label": label, "key": key, "savings": savings, "findings": count}
        for label, key, savings, count in zip(
            data[dimension], data["key"], data["Monthly savings"], data["findings"], strict=True
        )
    ]
    base = alt.Chart(alt.InlineData(values=rows)).encode(y=alt.Y("label:N", sort="-x", title=None))
    pick = alt.selection_point(name=SELECTION, fields=["key"])
    top = max(data["Monthly savings"], default=0) * LABEL_HEADROOM
    bars = base.mark_bar().encode(
        x=alt.X("savings:Q", title="Monthly savings", scale=alt.Scale(domain=[0, top or 1])),
        tooltip=[alt.Tooltip("label:N", title=dimension.capitalize()), alt.Tooltip("savings:Q", format=",.2f"),
                 alt.Tooltip("findings:Q")],
    ).add_params(pick)  # fmt: skip
    labels = base.mark_text(align="left", dx=4).encode(x="savings:Q", text=alt.Text("savings:Q", format=",.2f"))
    return alt.LayerChart(layer=[bars, labels], height=alt.Step(28))


def _breakdown(ctx: PageContext, column: Any, block: Mapping[str, Any], dimension: str) -> None:  # reason: st column
    names = {"rule": ctx.settings.labels.rules, "provider": ctx.settings.labels.providers}.get(dimension)
    data = presenters.breakdown_chart(block, dimension, names)
    column.markdown(f"**Savings by {dimension}**")
    filter_name = FILTER_BY_DIMENSION.get(dimension)
    if filter_name is None:
        column.altair_chart(_chart(data, dimension), use_container_width=True)
        return
    key = f"chart_{dimension}_{block['currency']}"
    event = column.altair_chart(_chart(data, dimension), use_container_width=True, on_select="rerun", key=key)
    picked = [point.get("key") for point in event["selection"].get(SELECTION, []) if point.get("key")]
    if picked:
        findings.request_filters(**{filter_name: picked[0]})
        ctx.navigate("findings")


def _currency(ctx: PageContext, block: Mapping[str, Any]) -> None:
    st.subheader(f"Savings ({block['currency']})")
    _headline(block, ctx.settings.days_per_month)
    for column, dimension in zip(cycle(st.columns(CHART_COLUMNS)), presenters.BREAKDOWN_DIMENSIONS, strict=False):
        _breakdown(ctx, column, block, dimension)
    st.caption("Click a rule or provider bar to see its findings.")
    with st.expander("Spend and savings figures"):
        _tiles(presenters.currency_kpis(block))


def render(ctx: PageContext) -> None:
    """Render the headline, next step and breakdowns from `GET /summary`.

    Raises:
        ApiError: when the API call fails (shown by the app's error boundary).
    """
    summary = ctx.api.summary()
    counts: Mapping[str, int] = summary.get("findings_by_status", {})
    currencies = summary.get("currencies", [])
    if not currencies:
        st.info("No billing data yet. Import billing exports on the Upload page, then run the analysis.")
        if st.button("Go to Upload", key="go_upload", type="primary"):
            ctx.navigate("upload")
        return
    _next_step(ctx, counts)
    for block in currencies:
        _currency(ctx, block)
    st.subheader("Findings")
    _tiles(presenters.status_kpis(summary))
