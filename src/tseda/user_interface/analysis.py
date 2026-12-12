"""Reusable layout and figure helpers for the Dash time-series workflow UI."""

import dash_bootstrap_components as dbc
import plotly.graph_objects as go
from dash import dcc, html


PLACEHOLDER_TEXT = {
    "preview": "Data Preview Table Placeholder",
    "kde": "KDE Plot Placeholder",
    "box": "Box Plot Placeholder",
    "scatter": "Scatter Plot Placeholder",
    "acf": "ACF Plot Placeholder",
    "pacf": "PACF Plot Placeholder",
}


def placeholder_block(text: str) -> html.Div:
    """Create a standard light placeholder block used during empty-state rendering."""
    return html.Div(text, className="p-3 border bg-light")


def assessment_placeholders() -> tuple[html.Div, html.Div, html.Div, html.Div, html.Div, html.Div]:
    """Return the six standard Step-1 placeholders in callback output order."""
    return (
        placeholder_block(PLACEHOLDER_TEXT["preview"]),
        placeholder_block(PLACEHOLDER_TEXT["kde"]),
        placeholder_block(PLACEHOLDER_TEXT["box"]),
        placeholder_block(PLACEHOLDER_TEXT["scatter"]),
        placeholder_block(PLACEHOLDER_TEXT["acf"]),
        placeholder_block(PLACEHOLDER_TEXT["pacf"]),
    )


def empty_figure(title: str) -> go.Figure:
    """Create a standard empty figure with a title and hidden grid."""
    fig = go.Figure()
    fig.update_layout(
        title=title,
        xaxis=dict(showgrid=False),
        yaxis=dict(showgrid=False),
    )
    return fig


def build_initial_assessment_layout() -> html.Div:
    """Create the Step-1 Initial Assessment layout."""
    return html.Div([
        html.H3("Initial Assessment of Time Series"),
        dbc.Row([
            dbc.Col(html.Div([
                dcc.Upload(
                    id="upload-data",
                    children=html.Div(["Drag and Drop or ", html.A("Select Files")]),
                    style={
                        "width": "100%",
                        "height": "60px",
                        "lineHeight": "60px",
                        "borderWidth": "1px",
                        "borderStyle": "dashed",
                        "textAlign": "center",
                    },
                ),
                dbc.Button("Clear Uploaded File", id="clear-upload-btn", color="danger", className="mt-3"),
                html.Div(id="upload-error-message", className="mt-3"),
                html.Div(id="process-guidance-message", className="mt-3"),
            ]), width=4),
            dbc.Col(html.Div(PLACEHOLDER_TEXT["preview"], id="data-preview-container", className="p-3 border bg-light"), width=8),
        ]),
        dbc.Row([
            dbc.Col(html.Div([
                dbc.Checklist(
                    options=[{"label": "Show KDE overlay", "value": "show"}],
                    value=["show"],
                    id="kde-overlay-toggle",
                    switch=True,
                    inline=True,
                ),
                html.Div([
                    dbc.Label("Histogram bin count", html_for="hist-bin-count-slider", className="mt-3"),
                    dcc.Slider(
                        id="hist-bin-count-slider",
                        min=0,
                        max=100,
                        step=1,
                        value=0,
                        marks={0: "Auto", 5: "5", 10: "10", 20: "20", 40: "40", 80: "80"},
                        tooltip={"placement": "bottom", "always_visible": False},
                    ),
                    html.Small("Use 0 for automatic bin sizing based on data spread.", className="text-muted"),
                ]),
            ]), width=12),
        ], className="mb-4"),
        dbc.Row([
            dbc.Col(dbc.Card([
                dbc.CardHeader(html.H5("Kernel Density Estimate", className="mb-0")),
                dbc.CardBody(html.Div(PLACEHOLDER_TEXT["kde"], id="kde-plot-container", className="p-3 bg-light")),
            ]), width=6),
            dbc.Col(dbc.Card([
                dbc.CardHeader(html.H5("Box Plot", className="mb-0")),
                dbc.CardBody(html.Div(PLACEHOLDER_TEXT["box"], id="box-plot-container", className="p-3 bg-light")),
            ]), width=6),
        ], className="mt-4"),
        dbc.Row([
            dbc.Col(dbc.Card([
                dbc.CardHeader(html.H5("Segmentation and analysis segment", className="mb-0")),
                dbc.CardBody([
                    html.Div([
                        html.P(
                            "Choose full-series analysis to bypass change-point detection, "
                            "or choose a detected regime to analyze only that active segment."
                        ),
                        dbc.Label("PELT model", html_for="segment-model-dropdown"),
                        dcc.Dropdown(
                            id="segment-model-dropdown",
                            options=[{"label": "Linear (l2)", "value": "l2"}, {"label": "RBF", "value": "rbf"}],
                            value="l2",
                            clearable=False,
                        ),
                        dbc.Button("Advisor", id="segment-advisor-btn", color="info", className="mt-3"),
                        html.Div(id="segment-advisor-output", className="mt-3 text-muted"),
                        dbc.Label("Analysis scope", html_for="selected-segment-dropdown", className="mt-3"),
                        dcc.Dropdown(id="selected-segment-dropdown", options=[], value=None, clearable=False),
                        html.Div(className="mt-3", children=[
                            dcc.Graph(id="segment-view-plot", config={"displayModeBar": False}, style={"height": "260px"}),
                        ]),
                        html.Small("The last segment is used by default; a short tail segment triggers a confirmation before applying a half-life-adjusted look-back.", className="text-muted d-block mt-2"),
                    ])
                ]),
            ]), width=12),
        ], className="mt-4"),
        dbc.Row([
            dbc.Col(dbc.Card([
                dbc.CardHeader(html.H5("Series Scatter Plot", className="mb-0")),
                dbc.CardBody(html.Div(PLACEHOLDER_TEXT["scatter"], id="scatter-plot-container", className="p-3 bg-light")),
            ]), width=12),
        ], className="mt-4"),
        dbc.Row([
            dbc.Col(dbc.Card([
                dbc.CardHeader(html.H5("Autocorrelation (ACF)", className="mb-0")),
                dbc.CardBody(html.Div(PLACEHOLDER_TEXT["acf"], id="acf-plot-container", className="p-3 bg-light")),
            ]), width=6),
            dbc.Col(dbc.Card([
                dbc.CardHeader(html.H5("Partial Autocorrelation (PACF)", className="mb-0")),
                dbc.CardBody(html.Div(PLACEHOLDER_TEXT["pacf"], id="pacf-plot-container", className="p-3 bg-light")),
            ]), width=6),
        ], className="mt-4"),
        dbc.Modal([
            dbc.ModalHeader(dbc.ModalTitle("Short final segment detected")),
            dbc.ModalBody([
                html.P(
                    "The final segment is shorter than the minimum analysis window for this cadence. "
                    "To keep the analysis statistically stable, tseda will blend in a half-life-weighted look-back from the preceding segment. "
                    "Please acknowledge this adjustment to continue with the adjusted segment for analysis."
                ),
                html.Div(id="segment-warning-detail", className="text-muted"),
            ]),
            dbc.ModalFooter([
                dbc.Button("Continue", id="segment-warning-continue-btn", color="primary"),
                dbc.Button("Cancel", id="segment-warning-cancel-btn", color="secondary"),
            ]),
        ], id="segment-warning-modal", is_open=False),
    ])


def build_logging_layout() -> html.Div:
    """Create the Step-3 Observation Logging layout."""
    return html.Div([
        html.H3("Observation Logging"),
        dbc.Card([
            dbc.CardHeader(html.H5("SSA Rank Diagnostics", className="mb-0")),
            dbc.CardBody([
                html.Div(id="ssa-aic-formulas", className="mb-3"),
                dbc.Row([
                    dbc.Col(dcc.Graph(id="variance-explained-rank-plot", style={"height": "320px"}), width=6),
                    dbc.Col(dcc.Graph(id="noise-variance-rank-plot", style={"height": "320px"}), width=6),
                ]),
            ]),
        ], className="mb-4"),
        dbc.Card([
            dbc.CardHeader(html.H5("Evidence Capture Preview", className="mb-0")),
            dbc.CardBody(html.Div(id="evidence-capture-preview")),
        ], className="mb-3"),
        dbc.Textarea(id="observation-text", placeholder="Add analyst notes here...", style={"height": "200px"}),
        dbc.Button("Save to Knowledge Base", id="save-to-kb-btn", color="success", className="mt-3"),
        html.Div(id="save-kb-feedback", className="mt-2"),
        dbc.Modal([
            dbc.ModalHeader(dbc.ModalTitle("Save Knowledge Base")),
            dbc.ModalBody([
                html.P("Select a directory and file name to save the knowledge base."),
                dbc.Label("Directory", html_for="save-dir-input"),
                dbc.Input(id="save-dir-input", type="text", placeholder="e.g. /home/user/knowledge_bases"),
                dbc.Label("File Name", html_for="save-filename-input", className="mt-2"),
                dbc.Input(id="save-filename-input", type="text", placeholder="e.g. analysis_kb.xml"),
            ]),
            dbc.ModalFooter([
                dbc.Button("Save", id="save-kb-confirm-btn", color="primary", className="me-2"),
                dbc.Button("Cancel", id="save-kb-cancel-btn", color="secondary"),
            ]),
        ], id="save-kb-modal", is_open=False),
    ])


def build_main_layout(assessment_layout: html.Div, decomposition_layout: html.Div, logging_layout: html.Div) -> dbc.Container:
    """Compose the full multi-step app shell from per-step layout factories."""
    return dbc.Container([
        dcc.Store(id="step-tracker", data=1),
        dcc.Store(id="analysis-complete-store", data=False),
        dcc.Store(id="dw-valid-store", data=False),
        dcc.Store(id="uploaded-file-store", storage_type="memory", data=None),
        dcc.Store(id="segment-selection-store", storage_type="memory", data=None),
        dcc.Store(id="segment-detection-store", storage_type="memory", data=False),
        dcc.Store(id="segment-warning-state", storage_type="memory", data={"open": False, "detail": ""}),
        dcc.Store(id="kb-save-dir-store", storage_type="memory", data=None),
        dcc.Store(id="kb-save-filename-store", storage_type="memory", data=None),
        dcc.Store(id="apply-grouping-trigger", data=0),
        dcc.Store(id="loess-fraction-store", data=0.05),
        dcc.Store(id="noisy-series-store", data=False),
        dcc.Store(id="refined-window-store", data=0),
        html.H1("Time Series Explorer", className="text-center my-4"),
        dbc.Progress([
            dbc.Progress(value=33, label="1. Assessment", id="p1", color="primary", bar=True),
            dbc.Progress(value=0, label="2. Analysis", id="p2", color="secondary", bar=True),
            dbc.Progress(value=0, label="3. Logging", id="p3", color="secondary", bar=True),
        ], className="mb-4", style={"height": "30px"}),
        html.Div(id="step1-container", children=assessment_layout, style={"display": "block"}),
        html.Div(id="step2-container", children=decomposition_layout, style={"display": "none"}),
        html.Div(id="step3-container", children=logging_layout, style={"display": "none"}),
        dbc.Row([
            dbc.Col(dbc.Button("\u2190 Previous", id="prev-btn", color="secondary", disabled=True), width="auto"),
            dbc.Col(dbc.Button("Next Step \u2192", id="next-btn", color="primary"), width="auto"),
        ], justify="center", className="mt-5"),
    ], fluid=True)
