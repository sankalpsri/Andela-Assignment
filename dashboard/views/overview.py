"""Overview page: finding counts, spend and savings per currency, savings breakdowns."""

import streamlit as st

from dashboard import presenters
from dashboard.context import PageContext
from dashboard.presenters import Kpi


def _tiles(kpis: list[Kpi]) -> None:
    for column, kpi in zip(st.columns(len(kpis)), kpis, strict=True):
        column.metric(kpi.label, kpi.value)


def render(ctx: PageContext) -> None:
    """Render the KPIs from `GET /summary`.

    Raises:
        ApiError: when the API call fails (shown by the app's error boundary).
    """
    summary = ctx.api.summary()
    st.subheader("Findings")
    _tiles(presenters.status_kpis(summary))
    currencies = summary.get("currencies", [])
    if not currencies:
        st.info("No billing data yet. Upload exports on the Upload page, then run the analysis.")
        return
    for block in currencies:
        st.subheader(f"Spend and savings ({block['currency']})")
        st.caption(presenters.period_caption(block))
        _tiles(presenters.currency_kpis(block))
        names = {"rule": ctx.settings.labels.rules, "provider": ctx.settings.labels.providers}
        for column, dimension in zip(st.columns(3), presenters.BREAKDOWN_DIMENSIONS, strict=True):
            chart = presenters.breakdown_chart(block, dimension, names.get(dimension))
            column.markdown(f"**Savings by {dimension}**")
            column.bar_chart(
                chart, x=dimension, y="Monthly savings", x_label=dimension.capitalize(), y_label="Monthly savings"
            )
