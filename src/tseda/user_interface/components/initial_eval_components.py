"""Reusable Plotly/Dash component factories for the Step-1 initial assessment panel."""

import inspect

from tseda.series_stats.sampling_prop import SamplingProp
from dash import Dash, html, dcc
from dash_ag_grid import AgGrid
import pandas as pd
import numpy as np
import plotly.graph_objects as go
from scipy.stats import gaussian_kde
from statsmodels.tsa.stattools import acf, pacf
from statsmodels.graphics.tsaplots import plot_acf, plot_pacf
from tseda.decomposition.ssa_decomposition import SSADecomposition
from tseda.segmentation.pelt_segmentation import infer_cadence_from_series, resolve_minimum_segment_points

def create_summary_table(sampling_prop: SamplingProp) -> AgGrid:
    """Build an AG Grid table displaying sampling properties.

    Args:
        sampling_prop: Populated :class:`~tseda.series_stats.sampling_prop.SamplingProp` instance.

    Returns:
        Dash AgGrid component showing property/value rows.
    """
    df = sampling_prop.view_properties()
    
    return AgGrid(
        columnDefs=[
            {
                "field": "property", 
                "headerName": "Property",
                "cellStyle": {"fontWeight": "bold", "backgroundColor": "#e8f4f8"}
            },
            {
                "field": "value", 
                "headerName": "Value",
                "cellStyle": {"backgroundColor": "#f9f9f9"}
            }
        ],
        rowData=df.to_dict('records'),
        defaultColDef={
            "flex": 1,
            "resizable": True,
            "sortable": True,
            "cellStyle": {"border": "1px solid #ddd", "padding": "8px"}
        },
        style={"height": "300px", "width": "100%"},
        className="ag-theme-alpine",
        dashGridOptions={
            "headerHeight": 40,
            "rowHeight": 35
        }
    )

def create_kde_plot(series: pd.Series, show_kde: bool = True, bin_count: int | None = None) -> go.Figure:
    """Build a combined histogram and KDE figure.

    Args:
        series: Numeric time series to visualize.
        show_kde: Whether to overlay the KDE curve on the histogram.
        bin_count: Explicit bin count; when ``None`` or ``<= 0`` bins are
            sized automatically using the IQR rule.

    Returns:
        Plotly figure with the histogram (and optional KDE curve).
    """
    clean_series = series.dropna()
    if clean_series.empty:
        raise ValueError('Series contains no numeric values for KDE/histogram plotting.')

    values = clean_series.values.astype(float)
    if bin_count is None or bin_count <= 0:
        q75, q25 = np.percentile(values, [75, 25])
        iqr = q75 - q25
        if iqr <= 0:
            iqr = np.std(values)
        bin_width = 2 * iqr * np.power(len(values), -1/3)
        if bin_width <= 0:
            bin_width = np.ptp(values) / 10 if np.ptp(values) > 0 else 1.0
        bin_count = max(1, int(np.ceil(np.ptp(values) / bin_width))) if np.ptp(values) > 0 else 10
    else:
        bin_count = max(1, int(bin_count))

    fig = go.Figure()
    fig.add_trace(
        go.Histogram(
            x=values,
            nbinsx=bin_count,
            histnorm='probability density',
            name='Value',
            marker_color='#7aa2f7',
            opacity=0.7,
        )
    )

    if show_kde:
        x_grid = np.linspace(float(values.min()), float(values.max()), 400)
        kde = gaussian_kde(values)
        fig.add_trace(
            go.Scatter(
                x=x_grid,
                y=kde(x_grid),
                mode='lines',
                name='KDE',
                line=dict(color='#0f4c81', width=2),
            )
        )

    fig.update_layout(
        title={"text": "Value Distribution with KDE", "x": 0.5, "xanchor": "center"},
        template="plotly_white",
        margin=dict(l=20, r=20, t=40, b=20),
        height=400,
        xaxis_title="Value",
        yaxis_title="Density",
        plot_bgcolor="rgba(0,0,0,0)",
        paper_bgcolor="rgba(0,0,0,0)",
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1)
    )

    return fig


def create_box_plot(series: pd.Series) -> go.Figure:
    """Build a box-plot figure showing value distribution.

    Args:
        series: Numeric time series to visualize.

    Returns:
        Plotly box-plot figure.
    """
    fig = go.Figure(
        go.Box(
            y=series,
            name="Value",
            boxmean='sd',
            marker=dict(color="#1170d7", opacity=0.8),
            line=dict(color="#0a58ca"),
            hovertemplate="Value: %{y}<extra></extra>"
        )
    )
    fig.update_layout(
        title={"text": "Value Distribution", "x": 0.5, "xanchor": "center"},
        template="plotly_white",
        margin=dict(l=20, r=20, t=40, b=20),
        height=400,
        yaxis_title="Value",
        plot_bgcolor="rgba(0,0,0,0)",
        paper_bgcolor="rgba(0,0,0,0)"
    )

    return fig


def create_scatter_plot(
    series: pd.Series,
    *,
    show_segmentation: bool = False,
    segment_boundaries: list[tuple[int, int]] | None = None,
) -> go.Figure:
    """Build a full-series scatter plot with optional regime overlays."""
    x_values = series.index
    y_values = series.values

    if len(series) >= 2:
        numeric_x = np.arange(len(series))
        coeffs = np.polyfit(numeric_x, y_values, 1)
        trend_values = np.polyval(coeffs, numeric_x)
    else:
        trend_values = y_values

    if not show_segmentation:
        boundaries: list[tuple[int, int]] = []
    elif segment_boundaries is not None:
        boundaries = [
            (max(0, int(start)), min(len(series), int(end)))
            for start, end in segment_boundaries
            if 0 <= int(start) < int(end)
        ]
    else:
        cadence = infer_cadence_from_series(series)
        min_points = resolve_minimum_segment_points(cadence=cadence, series=series)
        segment_count = max(2, min(5, len(series) // max(1, min_points))) if len(series) > 1 else 1
        boundaries = []
        if segment_count > 1:
            for idx in range(segment_count):
                start = idx * (len(series) // segment_count)
                end = len(series) if idx == segment_count - 1 else (idx + 1) * (len(series) // segment_count)
                boundaries.append((start, end))
        else:
            boundaries = [(0, len(series))]

    colors = ["#ff7f0e", "#4c78a8", "#54a24b", "#e45756", "#b279a2"]

    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=x_values,
            y=y_values,
            mode='markers+lines',
            name='Series',
            marker=dict(color='#d0d0d0', size=5, opacity=0.7),
            line=dict(color='#d0d0d0', width=1),
            hovertemplate="%{x}<br>Value: %{y}<extra></extra>"
        )
    )

    for idx, (start, end) in enumerate(boundaries):
        segment_x = x_values[start:end]
        segment_y = y_values[start:end]
        color = colors[idx % len(colors)]
        fig.add_trace(
            go.Scatter(
                x=segment_x,
                y=segment_y,
                mode='markers+lines',
                name=f'Segment {idx + 1}',
                marker=dict(color=color, size=6, opacity=0.9),
                line=dict(color=color, width=2),
                hovertemplate=f"%{{x}}<br>Segment {idx + 1}: %{{y}}<extra></extra>"
            )
        )

    fig.add_trace(
        go.Scatter(
            x=x_values,
            y=trend_values,
            mode='lines',
            name='Trend Line',
            line=dict(color='#636efa', width=2, dash='dash'),
            hovertemplate="%{x}<br>Trend: %{y:.2f}<extra></extra>"
        )
    )

    scope_label = "Change-point regimes" if show_segmentation else "Full-series scope"
    fig.update_layout(
        title={"text": f"Series Scatter Plot \u2014 {scope_label}", "x": 0.5, "xanchor": "center"},
        template="plotly_white",
        margin=dict(l=20, r=20, t=40, b=20),
        height=400,
        xaxis_title="Timestamp",
        yaxis_title="Value",
        plot_bgcolor="rgba(0,0,0,0)",
        paper_bgcolor="rgba(0,0,0,0)",
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1)
    )

    return fig


def create_acf_plot(series: pd.Series, lags: int = 40, segment_label: str | None = None) -> go.Figure:
    """Create an ACF (Autocorrelation Function) plot for the selected segment."""
    clean_series = series.dropna()
    if clean_series.empty:
        raise ValueError('Series contains no numeric values for ACF plotting.')
    
    # Adjust lags if series is too short
    max_lags = len(clean_series) - 1
    if lags > max_lags:
        lags = max_lags
    
    if lags <= 0:
        # Return empty plot for very short series
        fig = go.Figure()
        fig.add_annotation(
            text="Series too short for ACF analysis.",
            xref="paper", yref="paper",
            x=0.5, y=0.5,
            showarrow=False,
            font=dict(size=14)
        )
        fig.update_layout(
            title={"text": "Autocorrelation Function (ACF)", "x": 0.5, "xanchor": "center"},
            template="plotly_white",
            margin=dict(l=20, r=20, t=40, b=20),
            height=400,
            xaxis_title="Lag",
            yaxis_title="ACF"
        )
        return fig
    
    # Calculate ACF values and confidence intervals
    acf_kwargs = {"nlags": lags, "alpha": 0.05}
    if "result_object" in inspect.signature(acf).parameters:
        acf_kwargs["result_object"] = False
    acf_values, conf_int = acf(clean_series, **acf_kwargs)
    
    # Create figure
    fig = go.Figure()
    
    # Add ACF stem plot
    fig.add_trace(
        go.Bar(
            x=np.arange(len(acf_values)),
            y=acf_values,
            name='ACF',
            marker=dict(color='#1170d7'),
            width=0.4,
            hovertemplate="Lag: %{x}<br>ACF: %{y:.4f}<extra></extra>"
        )
    )
    
    # Add confidence interval bounds
    conf_lower = conf_int[:, 0] - acf_values
    conf_upper = conf_int[:, 1] - acf_values
    
    fig.add_trace(
        go.Scatter(
            x=np.arange(len(acf_values)),
            y=conf_upper,
            mode='lines',
            line=dict(color='rgba(0,0,0,0)'),
            showlegend=False,
            hoverinfo='skip'
        )
    )
    
    fig.add_trace(
        go.Scatter(
            x=np.arange(len(acf_values)),
            y=conf_lower,
            mode='lines',
            line=dict(color='rgba(0,0,0,0)'),
            fillcolor='rgba(68, 68, 68, 0.2)',
            fill='tonexty',
            name='95% Confidence Interval',
            hovertemplate="Lag: %{x}<extra></extra>"
        )
    )
    
    # Add zero line
    fig.add_hline(y=0, line_dash="dash", line_color="gray", opacity=0.5)
    
    title = f"Autocorrelation Function (ACF) \u2014 {segment_label}" if segment_label else "Autocorrelation Function (ACF)"
    fig.update_layout(
        title={"text": title, "x": 0.5, "xanchor": "center"},
        template="plotly_white",
        margin=dict(l=20, r=20, t=40, b=20),
        height=400,
        xaxis_title="Lag",
        yaxis_title="ACF",
        plot_bgcolor="rgba(0,0,0,0)",
        paper_bgcolor="rgba(0,0,0,0)",
        hovermode='x unified'
    )
    
    return fig


def create_pacf_plot(series: pd.Series, lags: int = 40, method: str = 'yw', segment_label: str | None = None) -> go.Figure:
    """Create a PACF (Partial Autocorrelation Function) plot for the selected segment."""
    clean_series = series.dropna()
    if clean_series.empty:
        raise ValueError('Series contains no numeric values for PACF plotting.')
    
    # Adjust lags if series is too short
    max_lags = len(clean_series) // 2 - 1  # PACF can use up to 50% of sample size
    if lags > max_lags:
        lags = max(max_lags, 1)  # At least 1 lag
    
    if lags <= 0:
        # Return empty plot for very short series
        fig = go.Figure()
        fig.add_annotation(
            text="Series too short for PACF analysis.",
            xref="paper", yref="paper",
            x=0.5, y=0.5,
            showarrow=False,
            font=dict(size=14)
        )
        fig.update_layout(
            title={"text": "Partial Autocorrelation Function (PACF)", "x": 0.5, "xanchor": "center"},
            template="plotly_white",
            margin=dict(l=20, r=20, t=40, b=20),
            height=400,
            xaxis_title="Lag",
            yaxis_title="PACF"
        )
        return fig
    
    # Calculate PACF values and confidence intervals
    pacf_values, conf_int = pacf(clean_series, nlags=lags, method=method, alpha=0.05)
    
    # Create figure
    fig = go.Figure()
    
    # Add PACF stem plot
    fig.add_trace(
        go.Bar(
            x=np.arange(len(pacf_values)),
            y=pacf_values,
            name='PACF',
            marker=dict(color='#ff7f0e'),
            width=0.4,
            hovertemplate="Lag: %{x}<br>PACF: %{y:.4f}<extra></extra>"
        )
    )
    
    # Add confidence interval bounds
    conf_lower = conf_int[:, 0] - pacf_values
    conf_upper = conf_int[:, 1] - pacf_values
    
    fig.add_trace(
        go.Scatter(
            x=np.arange(len(pacf_values)),
            y=conf_upper,
            mode='lines',
            line=dict(color='rgba(0,0,0,0)'),
            showlegend=False,
            hoverinfo='skip'
        )
    )
    
    fig.add_trace(
        go.Scatter(
            x=np.arange(len(pacf_values)),
            y=conf_lower,
            mode='lines',
            line=dict(color='rgba(0,0,0,0)'),
            fillcolor='rgba(68, 68, 68, 0.2)',
            fill='tonexty',
            name='95% Confidence Interval',
            hovertemplate="Lag: %{x}<extra></extra>"
        )
    )
    
    # Add zero line
    fig.add_hline(y=0, line_dash="dash", line_color="gray", opacity=0.5)
    
    title = f"Partial Autocorrelation Function (PACF) \u2014 {segment_label}" if segment_label else "Partial Autocorrelation Function (PACF)"
    fig.update_layout(
        title={"text": title, "x": 0.5, "xanchor": "center"},
        template="plotly_white",
        margin=dict(l=20, r=20, t=40, b=20),
        height=400,
        xaxis_title="Lag",
        yaxis_title="PACF",
        plot_bgcolor="rgba(0,0,0,0)",
        paper_bgcolor="rgba(0,0,0,0)",
        hovermode='x unified'
    )

    return fig


def create_ssa_decomposition_plot(series: pd.Series, window_size: int, trend_components: list = None, seasonal_components: list = None) -> go.Figure:
    """Create an SSA (Singular Spectrum Analysis) decomposition plot.
    
    Args:
        series: Time series data
        window_size: Window size for SSA decomposition
        trend_components: List of component indices for trend (default: [0, 1])
        seasonal_components: List of component indices for seasonality (default: [2, 3])
        
    Returns:
        dcc.Graph component containing the SSA decomposition plot
    """
    if window_size <= 0:
        # Return empty plot with message when window_size is invalid
        fig = go.Figure()
        fig.add_annotation(
            text="SSA decomposition requires a valid window size (> 0).<br>Please upload time series data first.",
            xref="paper", yref="paper",
            x=0.5, y=0.5,
            showarrow=False,
            font=dict(size=14)
        )
        fig.update_layout(
            title={"text": "SSA Decomposition (Window Size: Invalid)", "x": 0.5, "xanchor": "center"},
            template="plotly_white",
            margin=dict(l=20, r=20, t=40, b=20),
            height=400,
            xaxis_title="Time",
            yaxis_title="Value"
        )
        return fig
    
    if trend_components is None:
        trend_components = [0, 1]
    if seasonal_components is None:
        seasonal_components = [2, 3]
    
    try:
        # Prepare data for SSA (needs date and signal columns)
        df = series.reset_index()
        df.columns = ['date', 'signal']
        
        # Create SSA decomposition
        ssa = SSADecomposition(df, window=window_size)
        
        # Reconstruct trend and seasonal components
        ssa._ssa.reconstruct(groups={'Trend': trend_components, 'Seasonal': seasonal_components})
        
        # Create plotly figure
        fig = go.Figure()
        
        # Add original series
        fig.add_trace(
            go.Scatter(
                x=series.index,
                y=series.values,
                mode='lines',
                name='Original',
                line=dict(color='#1f77b4', width=2),
                hovertemplate="%{x}<br>Original: %{y:.4f}<extra></extra>"
            )
        )
        
        # Add trend component
        if 'Trend' in ssa._ssa.groups and len(ssa._ssa['Trend']) > 0:
            trend_series = ssa._ssa['Trend']
            # Use the same index as the original series
            fig.add_trace(
                go.Scatter(
                    x=series.index[:len(trend_series)],  # Match length with trend series
                    y=trend_series.values,
                    mode='lines',
                    name='Trend',
                    line=dict(color='#ff7f0e', width=2, dash='dash'),
                    hovertemplate="%{x}<br>Trend: %{y:.4f}<extra></extra>"
                )
            )
        
        # Add seasonal component
        if 'Seasonal' in ssa._ssa.groups and len(ssa._ssa['Seasonal']) > 0:
            seasonal_series = ssa._ssa['Seasonal']
            # Use the same index as the original series
            fig.add_trace(
                go.Scatter(
                    x=series.index[:len(seasonal_series)],  # Match length with seasonal series
                    y=seasonal_series.values,
                    mode='lines',
                    name='Seasonal',
                    line=dict(color='#2ca02c', width=2, dash='dot'),
                    hovertemplate="%{x}<br>Seasonal: %{y:.4f}<extra></extra>"
                )
            )
        
        fig.update_layout(
            title={"text": f"SSA Decomposition (Window Size: {window_size})", "x": 0.5, "xanchor": "center"},
            template="plotly_white",
            margin=dict(l=20, r=20, t=40, b=20),
            height=400,
            xaxis_title="Time",
            yaxis_title="Value",
            plot_bgcolor="rgba(0,0,0,0)",
            paper_bgcolor="rgba(0,0,0,0)",
            hovermode='x unified',
            legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1)
        )
        
        return fig
    
    except Exception as e:
        # Return error plot if SSA decomposition fails
        fig = go.Figure()
        fig.add_annotation(
            text=f"SSA decomposition failed: {str(e)}<br>Please check your data and window size.",
            xref="paper", yref="paper",
            x=0.5, y=0.5,
            showarrow=False,
            font=dict(size=12)
        )
        fig.update_layout(
            title={"text": f"SSA Decomposition Error (Window Size: {window_size})", "x": 0.5, "xanchor": "center"},
            template="plotly_white",
            margin=dict(l=20, r=20, t=40, b=20),
            height=400,
            xaxis_title="Time",
            yaxis_title="Value"
        )
        return fig
