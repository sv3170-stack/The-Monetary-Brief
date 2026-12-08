"""Publication-style Plotly charts for The Monetary Brief."""

import numpy as np
import plotly.graph_objects as go
from plotly.subplots import make_subplots

IVORY = "#F8F5EE"
FOREST = "#173E39"
COPPER = "#B66A49"
SLATE = "#64899A"
CHARCOAL = "#242724"
GRID = "#DDD8CD"
BANK_COLORS = {
    "USD": FOREST, "EUR": "#426E81", "GBP": "#A65334", "JPY": "#75617D", "AUD": "#6B7040",
}
COLORS = (FOREST, COPPER, SLATE, "#75617D", "#6B7040")


def styled(figure, *, height=370, hovermode="x unified"):
    figure.update_layout(
        template="plotly_white", paper_bgcolor=IVORY, plot_bgcolor=IVORY,
        font={"color": CHARCOAL, "family": "Arial, sans-serif", "size": 12},
        height=height, hovermode=hovermode,
        margin={"l": 10, "r": 18, "t": 40, "b": 16},
        legend={"orientation": "h", "y": 1.04, "yanchor": "bottom", "tracegroupgap": 8},
        hoverlabel={"bgcolor": IVORY, "font_color": CHARCOAL},
    )
    figure.update_xaxes(gridcolor=GRID, zerolinecolor=GRID, linecolor=GRID, automargin=True)
    figure.update_yaxes(gridcolor=GRID, zerolinecolor="#A7A297", linecolor=GRID, automargin=True)
    return figure


def history_chart(series, units, *, stepped=False, period_label=False, colors=None, height=370):
    figure = go.Figure()
    colors = colors or {}
    for position, (label, values) in enumerate(series.items()):
        figure.add_trace(go.Scatter(
            x=values.index, y=values, name=label, mode="lines", connectgaps=False,
            line={"color": colors.get(label, COLORS[position % len(COLORS)]), "width": 2,
                  "shape": "hv" if stepped else "linear"},
            hovertemplate="%{y:,.2f}<extra>%{fullData.name}</extra>",
        ))
    styled(figure, height=height)
    figure.update_yaxes(title_text=units)
    figure.update_xaxes(
        title_text="Reference period" if period_label else "Observation date",
        hoverformat="%b %Y" if period_label else "%d %b %Y",
        tickformat="%b %Y",
    )
    return figure


def differential_heatmap(matrix):
    maximum = np.nanmax(np.abs(matrix.to_numpy())) if matrix.notna().any().any() else 1
    limit = max(float(maximum), 1)
    figure = go.Figure(go.Heatmap(
        z=matrix.to_numpy(), x=list(matrix.columns), y=list(matrix.index),
        colorscale=[[0, "#C98365"], [0.5, IVORY], [1, "#7BA79F"]],
        zmin=-limit, zmax=limit, xgap=2, ygap=2,
        texttemplate="%{z:+.1f}", textfont={"color": CHARCOAL}, hoverongaps=False,
        colorbar={"title": "bp", "thickness": 12},
        hovertemplate="Base %{y} · Quote %{x}<br>%{z:+.1f} bp<extra></extra>",
    ))
    styled(figure, height=410, hovermode="closest")
    figure.update_xaxes(title_text="Quote currency", side="top")
    figure.update_yaxes(title_text="Base currency", autorange="reversed")
    return figure


def fx_divergence_chart(fx, differential, units):
    figure = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=.1)
    figure.add_trace(go.Scatter(
        x=fx.index, y=fx, name="FX fixing", line={"color": FOREST}, connectgaps=False,
        hovertemplate="%{y:,.4f}<extra>FX fixing</extra>",
    ), row=1, col=1)
    figure.add_trace(go.Scatter(
        x=differential.index, y=differential, name="Policy differential",
        line={"color": COPPER}, connectgaps=False,
        hovertemplate="%{y:+.1f} bp<extra>Policy differential</extra>",
    ), row=2, col=1)
    styled(figure, height=440)
    figure.update_yaxes(title_text=units, row=1, col=1)
    figure.update_yaxes(title_text="Base − quote (bp)", row=2, col=1)
    figure.update_xaxes(tickformat="%b %Y", hoverformat="%b %Y", title_text="Month", row=2, col=1)
    return figure


def regression_chart(sample, predictor, response, regression, x_title):
    coefficients = regression.coefficients["Coefficient"]
    points = sample.sort_values(predictor)
    figure = go.Figure([
        go.Scatter(
            x=sample[predictor], y=sample[response], mode="markers", name="Monthly observation",
            marker={"color": SLATE, "size": 7, "opacity": .73}, text=sample.index.astype(str),
            hovertemplate="%{text}<br>%{x:+.2f} bp · %{y:+.2f}%<extra></extra>",
        ),
        go.Scatter(
            x=points[predictor], y=coefficients["Intercept"] + points[predictor] * coefficients[predictor],
            mode="lines", name="OLS fitted line", line={"color": COPPER, "width": 2},
        ),
    ])
    styled(figure, height=365, hovermode="closest")
    figure.update_xaxes(title_text=x_title)
    figure.update_yaxes(title_text="Monthly FX log return (%)")
    return figure


def real_rate_chart(rates):
    figure = go.Figure(go.Bar(
        x=rates.index, y=rates, marker_color=[BANK_COLORS[key] for key in rates.index],
        hovertemplate="%{x}<br>%{y:+.2f}%<extra></extra>",
    ))
    styled(figure, height=285, hovermode="closest")
    figure.update_yaxes(title_text="Indicative real rate (%)")
    return figure


def window_correlation_chart(matrix):
    figure = go.Figure(go.Heatmap(
        z=matrix.to_numpy(), x=list(matrix.columns), y=list(matrix.index),
        colorscale=[[0, "#C98365"], [.5, IVORY], [1, "#7BA79F"]],
        zmin=-1, zmax=1, xgap=2, ygap=2, hoverongaps=False,
        texttemplate="%{z:+.2f}", textfont={"color": CHARCOAL},
        colorbar={"title": "Pearson r", "thickness": 12},
        hovertemplate="%{y} · %{x}<br>r = %{z:+.3f}<extra></extra>",
    ))
    styled(figure, height=300, hovermode="closest")
    figure.update_yaxes(autorange="reversed")
    return figure
