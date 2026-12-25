"""
Visualisierung der Energiesystem-Simulation mittels Plotly.
"""

from typing import List

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from src.constants import MONTH_NAMES


def generate_time_ticks(df_slice: pd.DataFrame) -> tuple[List[pd.Timestamp], List[str]]:
    """
    Erzeugt Zeitstempel und formatierte Beschriftungen für 00:00 Uhr und 12:00 Uhr.
    """
    tick_vals: List[pd.Timestamp] = []
    tick_texts: List[str] = []

    if df_slice.empty:
        return tick_vals, tick_texts

    tz = df_slice['Zeitstempel'].dt.tz
    ts_set = set(df_slice['Zeitstempel'])
    unique_dates = df_slice['Zeitstempel'].dt.date.unique()
    for d in unique_dates:
        t_00 = pd.Timestamp(f"{d} 00:00:00", tz=tz)
        t_12 = pd.Timestamp(f"{d} 12:00:00", tz=tz)

        if t_00 in ts_set:
            tick_vals.append(t_00)
            tick_texts.append(t_00.strftime("%d.%m."))

        if t_12 in ts_set:
            tick_vals.append(t_12)
            tick_texts.append("12:00")

    return tick_vals, tick_texts


def create_detail_energy_flow_chart(
    df: pd.DataFrame,
    start_day: int,
    days_count: int = 7,
    bat_kwh: float = 0.0,
    ev_bat_kwh: float = 0.0,
    v2h_enabled: bool = False,
) -> go.Figure:
    """
    Erstellt ein interaktives 2-Achsen-Plotly-Diagramm für den ausgewählten Zeitabschnitt.
    Linke Y-Achse: Leistungen (kW) inkl. Netzbezug und Batterie-Entladung.
    Rechte Y-Achse: Speicher-Ladezustände (kWh).
    """
    df_detail = df[(df['Tag'] >= start_day) & (df['Tag'] < start_day + days_count)]
    tick_vals, tick_texts = generate_time_ticks(df_detail)

    fig = make_subplots(specs=[[{"secondary_y": True}]])

    # 1. PV Ertrag (Flächendigramm)
    fig.add_trace(
        go.Scatter(
            x=df_detail['Zeitstempel'],
            y=df_detail['PV_Erzeugung'],
            name='PV Ertrag',
            fill='tozeroy',
            line=dict(color='rgba(255, 193, 7, 0.9)', width=1.5),
            fillcolor='rgba(255, 193, 7, 0.22)',
        ),
        secondary_y=False,
    )

    # 2. Netzbezug (hervorgehoben, damit bezogene Netzmenge sofort erkennbar ist)
    if 'Netzbezug' in df_detail.columns:
        fig.add_trace(
            go.Scatter(
                x=df_detail['Zeitstempel'],
                y=df_detail['Netzbezug'],
                name='Netzbezug',
                fill='tozeroy',
                line=dict(color='#c62828', width=2.0),
                fillcolor='rgba(214, 39, 40, 0.22)',
            ),
            secondary_y=False,
        )

    # 3. Gesamtverbrauch
    fig.add_trace(
        go.Scatter(
            x=df_detail['Zeitstempel'],
            y=df_detail['Verbrauch_Gesamt'],
            name='Verbrauch Gesamt',
            line=dict(color='#222222', width=2.0),
        ),
        secondary_y=False,
    )

    # 4. Batterie- & V2H-Entladung (linke Y-Achse)
    if bat_kwh > 0 and 'Batterie_Entladung' in df_detail.columns:
        fig.add_trace(
            go.Scatter(
                x=df_detail['Zeitstempel'],
                y=df_detail['Batterie_Entladung'],
                name='Speicher-Entladung',
                line=dict(color='#1f77b4', width=1.8),
            ),
            secondary_y=False,
        )

    if v2h_enabled and ev_bat_kwh > 0 and 'V2H_Entladung' in df_detail.columns:
        fig.add_trace(
            go.Scatter(
                x=df_detail['Zeitstempel'],
                y=df_detail['V2H_Entladung'],
                name='KIA V2H-Entladung',
                line=dict(color='#9467bd', width=1.9),
            ),
            secondary_y=False,
        )

    # 5. Einzelverbräuche (in Legende umschaltbar)
    fig.add_trace(
        go.Scatter(
            x=df_detail['Zeitstempel'],
            y=df_detail['Verbrauch_Haushalt'],
            name='Haushalt (H0)',
            line=dict(color='rgba(120, 120, 120, 0.9)', dash='dash', width=1.3),
            visible='legendonly',
        ),
        secondary_y=False,
    )

    fig.add_trace(
        go.Scatter(
            x=df_detail['Zeitstempel'],
            y=df_detail['Verbrauch_EV'],
            name='EV Ladung',
            line=dict(color='#00897b', width=1.6),
            visible='legendonly',
        ),
        secondary_y=False,
    )

    fig.add_trace(
        go.Scatter(
            x=df_detail['Zeitstempel'],
            y=df_detail['Verbrauch_Klima'],
            name='Klima / Zuheizung',
            line=dict(color='#ff7f0e', width=1.5),
            visible='legendonly',
        ),
        secondary_y=False,
    )

    # 6. Optionale Überschussflüsse
    if 'Netzeinspeisung' in df_detail.columns:
        fig.add_trace(
            go.Scatter(
                x=df_detail['Zeitstempel'],
                y=df_detail['Netzeinspeisung'],
                name='Netzeinspeisung',
                line=dict(color='#17becf', dash='dash', width=1.4),
                visible='legendonly',
            ),
            secondary_y=False,
        )

    if 'Heizstab' in df_detail.columns:
        fig.add_trace(
            go.Scatter(
                x=df_detail['Zeitstempel'],
                y=df_detail['Heizstab'],
                name='Heizstab',
                line=dict(color='#e377c2', dash='dash', width=1.4),
                visible='legendonly',
            ),
            secondary_y=False,
        )

    # 7. Ladezustände auf rechter Y-Achse (Hausspeicher & KIA EV6)
    has_bat_soc = bat_kwh > 0 and 'Batterie_SoC' in df_detail.columns
    has_ev_soc = ev_bat_kwh > 0 and 'EV_SoC' in df_detail.columns
    has_soc = has_bat_soc or has_ev_soc
    if has_bat_soc:
        fig.add_trace(
            go.Scatter(
                x=df_detail['Zeitstempel'],
                y=df_detail['Batterie_SoC'],
                name='Hausspeicher SoC (kWh)',
                line=dict(color='#1f77b4', dash='dot', width=2.0),
            ),
            secondary_y=True,
        )
    if has_ev_soc:
        fig.add_trace(
            go.Scatter(
                x=df_detail['Zeitstempel'],
                y=df_detail['EV_SoC'],
                name='KIA EV-SoC (kWh)',
                line=dict(color='#00897b', dash='dot', width=2.0),
            ),
            secondary_y=True,
        )

    fig.update_xaxes(
        tickmode='array',
        tickvals=tick_vals,
        ticktext=tick_texts,
        showgrid=True,
        gridcolor='rgba(220, 220, 220, 0.6)',
        title_text="Datum / Uhrzeit",
    )

    fig.update_yaxes(
        title_text="Leistung (kW)",
        showgrid=True,
        gridcolor='rgba(220, 220, 220, 0.6)',
        rangemode='tozero',
        secondary_y=False,
    )

    fig.update_yaxes(
        title_text="Ladezustand (kWh)" if has_soc else "",
        showgrid=False,
        showticklabels=has_soc,
        rangemode='tozero',
        secondary_y=True,
    )

    fig.update_layout(
        template="plotly_white",
        hovermode="x unified",
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=1.02,
            xanchor="left",
            x=0,
        ),
        margin=dict(l=20, r=20, t=55, b=20),
        height=540,
    )

    return fig


def create_monthly_balance_chart(df: pd.DataFrame) -> go.Figure:
    """
    Erstellt ein gestapeltes Monats-Balkendiagramm (Jan–Dez) zur Verbrauchsdeckung
    (Direktverbrauch PV, Speicher-Entladung, Netzbezug) plus PV-Ertrag als Linie.
    """
    month_idx = df['Zeitstempel'].dt.month - 1
    monthly = df.assign(_month=month_idx).groupby('_month').sum(numeric_only=True)
    monthly = monthly.reindex(range(12), fill_value=0.0)
    labels = [m[:3] for m in MONTH_NAMES]

    fig = go.Figure()

    fig.add_trace(go.Bar(
        x=labels,
        y=monthly['Direktverbrauch'],
        name='Direktverbrauch PV',
        marker_color='#2ca02c',
    ))

    if 'Batterie_Entladung' in monthly.columns and monthly['Batterie_Entladung'].sum() > 0:
        fig.add_trace(go.Bar(
            x=labels,
            y=monthly['Batterie_Entladung'],
            name='Hausspeicher-Entladung',
            marker_color='#1f77b4',
        ))

    if 'V2H_Entladung' in monthly.columns and monthly['V2H_Entladung'].sum() > 0:
        fig.add_trace(go.Bar(
            x=labels,
            y=monthly['V2H_Entladung'],
            name='KIA V2H-Entladung',
            marker_color='#9467bd',
        ))

    fig.add_trace(go.Bar(
        x=labels,
        y=monthly['Netzbezug'],
        name='Netzbezug',
        marker_color='#c62828',
    ))

    fig.add_trace(go.Scatter(
        x=labels,
        y=monthly['PV_Erzeugung'],
        name='PV Ertrag',
        mode='lines+markers',
        line=dict(color='#f9a825', width=2.2),
        marker=dict(size=6),
    ))

    fig.update_layout(
        barmode='stack',
        xaxis_title="Monat",
        yaxis_title="Energie (kWh)",
        template="plotly_white",
        hovermode="x unified",
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=1.02,
            xanchor="left",
            x=0,
        ),
        margin=dict(l=20, r=20, t=50, b=20),
        height=420,
    )

    return fig


def _format_heatmap_value(val: float, decimals: int) -> str:
    rounded = round(float(val), decimals)
    if rounded == 0.0:
        rounded = 0.0
    return f"{rounded:,.{decimals}f}".replace(",", "_").replace(".", ",").replace("_", ".")


def create_optimization_heatmap(
    df_opt: pd.DataFrame,
    v2h_enabled: bool,
    metric_col: str,
    metric_label: str,
    higher_is_better: bool = True,
    value_format: str = "{:.0f}",
) -> go.Figure:
    """
    Erstellt eine 2D-Heatmap (PV kWp × Hausspeicher kWh) für die Optimierungsergebnisse.
    Behält Zeilen/Spalten mit ausschließlich NaN/None bei, damit Achsen konsistent bleiben.
    """
    title_base = "Mit KIA-V2H" if v2h_enabled else "Ohne V2H"
    sub = df_opt[df_opt["v2h_enabled"] == v2h_enabled]
    fig = go.Figure()
    if sub.empty:
        fig.update_layout(
            title=f"{title_base} (keine Daten)",
            template="plotly_white",
            height=360,
        )
        return fig

    pivot = sub.pivot_table(
        index="bat_kwh",
        columns="pv_kwp",
        values=metric_col,
        aggfunc="first",
        dropna=False,
    )
    pivot = pivot.sort_index(axis=0, ascending=True).sort_index(axis=1, ascending=True)

    if pivot.empty or bool(pivot.isna().all().all()):
        fig.update_layout(
            title=f"{title_base} (keine gültigen Werte)",
            template="plotly_white",
            height=360,
        )
        return fig

    # Dezimalstellen aus value_format ableiten (z. B. "{:.1f}" -> 1)
    decimals = 0
    if "." in value_format and "f" in value_format:
        try:
            decimals = int(value_format.split(".")[1].split("f")[0])
        except ValueError:
            decimals = 0

    z_vals = pivot.to_numpy(dtype=float)
    text_matrix = [
        [
            _format_heatmap_value(val, decimals) if pd.notna(val) else "–"
            for val in row
        ]
        for row in z_vals
    ]

    fig.add_trace(
        go.Heatmap(
            x=[f"{x:g} kWp" for x in pivot.columns],
            y=[f"{y:g} kWh" for y in pivot.index],
            z=z_vals,
            text=text_matrix,
            texttemplate="%{text}",
            colorscale="RdYlGn" if higher_is_better else "RdYlGn_r",
            colorbar=dict(title=metric_label),
            hovertemplate="PV: %{x}<br>Speicher: %{y}<br>" + metric_label + ": %{text}<extra></extra>",
        )
    )

    fig.update_layout(
        title=title_base,
        xaxis_title="PV-Leistung (kWp)",
        yaxis_title="Hausspeicher (kWh)",
        template="plotly_white",
        margin=dict(l=20, r=20, t=45, b=20),
        height=390,
    )
    return fig
