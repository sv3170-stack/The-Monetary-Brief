"""Plotly charts with consistent terminal styling."""

import plotly.graph_objects as go

COLORS = ("#66DBC2", "#82A7FF", "#FFC477", "#ECA5D2", "#B6A0F6")


def history_chart(series, units, *, stepped=False, period_label=False):
    figure = go.Figure()
    for color, (label, values) in zip(COLORS, series.items()):
        figure.add_trace(go.Scatter(
            x=values.index, y=values, name=label, mode="lines", connectgaps=False,
            line={"color": color, "width": 2, "shape": "hv" if stepped else "linear"},
        ))
    figure.update_layout(
        template="plotly_dark", paper_bgcolor="#0B111B", plot_bgcolor="#111A28",
        font={"color": "#DCE6F4"}, height=410, hovermode="x unified",
        margin={"l": 12, "r": 16, "t": 24, "b": 12},
        legend={"orientation": "h", "y": 1.04, "yanchor": "bottom"},
        yaxis={"title": units, "gridcolor": "#263346", "zerolinecolor": "#405370"},
        xaxis={
            "gridcolor": "#263346", "title": "Reference period" if period_label else "Observation date",
            "rangeselector": {
                "bgcolor": "#203049", "activecolor": "#365671", "font": {"color": "#E3EBF5"},
                "buttons": [
                    {"count": 1, "label": "1Y", "step": "year", "stepmode": "backward"},
                    {"count": 5, "label": "5Y", "step": "year", "stepmode": "backward"},
                    {"label": "All", "step": "all"},
                ],
            },
        },
    )
    return figure
