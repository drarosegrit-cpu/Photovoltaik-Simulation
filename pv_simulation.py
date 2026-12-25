"""
Hauptanwendung: PV- und Last-Simulation (8760 Stunden).
Streamlit Dashboard zur Energiesystem- und Wirtschaftlichkeitsanalyse.
"""

from dataclasses import replace
from pathlib import Path
import sys

# Projektpfad für Modulimporte sicherstellen
sys.path.insert(0, str(Path(__file__).resolve().parent))

import pandas as pd
import streamlit as st

from src.constants import (
    DEFAULT_ANALYSIS_YEARS,
    DEFAULT_BAT_ROUNDTRIP_EFFICIENCY,
    DEFAULT_BATTERY_COST_PER_KWH_EUR,
    DEFAULT_EV_BATTERY_KWH,
    DEFAULT_EV_CHARGE_KW,
    DEFAULT_EV_KM_PER_MONTH,
    DEFAULT_EV_KWH_PER_100KM,
    DEFAULT_EV_MAX_SOC_PCT,
    DEFAULT_EV_MIN_SOC_PCT,
    DEFAULT_EV_V2H_DISCHARGE_KW,
    DEFAULT_FEED_IN_TARIFF_EUR_KWH,
    DEFAULT_HEIZSTAB_COST_EUR,
    DEFAULT_PRESENCE,
    DEFAULT_PV_BASE_COST_EUR,
    DEFAULT_PV_COST_PER_KWP_EUR,
    DEFAULT_V2H_WALLBOX_COST_EUR,
    MONTH_NAMES,
    WEEKDAYS,
)
from src.economics import EconomicsConfig, calculate_investment
from src.optimizer import (
    OptimizationGoal,
    build_optimization_result,
    evaluate_optimization_grid,
)
from src.profiles import (
    TimeGrid,
    calculate_ev_annual_kwh,
    create_time_grid,
    generate_all_profiles,
)
from src.simulation import (
    BatteryConfig,
    EVConfig,
    SimulationConfig,
    SimulationResult,
    run_simulation,
)
from src.visualization import (
    create_detail_energy_flow_chart,
    create_monthly_balance_chart,
    create_optimization_heatmap,
)


def format_de(value: float, decimals: int = 0) -> str:
    """Formatiert Zahlen nach deutscher Schreibweise (Punkt als Tausender-, Komma als Dezimaltrennzeichen)."""
    rounded = round(float(value), decimals)
    if rounded == 0.0:
        rounded = 0.0
    return f"{rounded:,.{decimals}f}".replace(",", "_").replace(".", ",").replace("_", ".")


def format_de_signed(value: float, decimals: int = 0) -> str:
    """Formatiert Differenzwerte mit explizitem Vorzeichen und ohne -0."""
    rounded = round(float(value), decimals)
    if rounded == 0.0:
        return format_de(0.0, decimals)
    sign = "+" if rounded > 0.0 else "−"
    return f"{sign}{format_de(abs(rounded), decimals)}"


@st.cache_data
def get_time_grid() -> TimeGrid:
    """Erzeugt und cacht das standardisierte 8760-Stunden-Zeitgitter."""
    return create_time_grid()


@st.cache_data(max_entries=64)
def run_cached_simulation(
    verbrauch_haushalt: float,
    verbrauch_ev: float,
    ev_days: tuple[str, ...],
    ev_start: int,
    ev_end: int,
    verbrauch_klima: float,
    monat_anwesenheit_items: tuple[tuple[str, int], ...],
    pv_kwp: float,
    bat_cfg: BatteryConfig,
    ev_cfg: EVConfig,
    heizstab_kw: float,
    economics: EconomicsConfig,
) -> SimulationResult:
    """Generiert die Last-/Erzeugungsprofile und führt die Simulation gecacht aus."""
    time_grid = get_time_grid()
    profiles = generate_all_profiles(
        verbrauch_haushalt=verbrauch_haushalt,
        verbrauch_ev=verbrauch_ev,
        ev_days=list(ev_days),
        ev_start=ev_start,
        ev_end=ev_end,
        verbrauch_klima=verbrauch_klima,
        monat_anwesenheit=dict(monat_anwesenheit_items),
        pv_kwp=pv_kwp,
        time_grid=time_grid,
    )
    sim_config = SimulationConfig(
        pv_kwp=pv_kwp,
        bat_kwh=bat_cfg.capacity_kwh,
        heizstab_kw=heizstab_kw,
        battery=bat_cfg,
        ev=ev_cfg,
        economics=economics,
    )
    return run_simulation(sim_config, profiles)


@st.cache_data(max_entries=16)
def run_cached_optimization_table(
    verbrauch_haushalt: float,
    verbrauch_ev: float,
    ev_days: tuple[str, ...],
    ev_start: int,
    ev_end: int,
    verbrauch_klima: float,
    monat_anwesenheit_items: tuple[tuple[str, int], ...],
    bat_efficiency: float,
    ev_cfg_base: EVConfig,
    heizstab_kw: float,
    economics: EconomicsConfig,
    pv_kwp_values: tuple[float, ...],
    bat_kwh_values: tuple[float, ...],
    v2h_options: tuple[bool, ...],
) -> pd.DataFrame:
    """
    Berechnet und cacht die rohe Grid-Search-Tabelle unabhängig von
    Zielkriterium, Budgetlimit und V2H-Schalter der Simulationsansicht.
    """
    time_grid = get_time_grid()
    base_profiles = generate_all_profiles(
        verbrauch_haushalt=verbrauch_haushalt,
        verbrauch_ev=verbrauch_ev,
        ev_days=list(ev_days),
        ev_start=ev_start,
        ev_end=ev_end,
        verbrauch_klima=verbrauch_klima,
        monat_anwesenheit=dict(monat_anwesenheit_items),
        pv_kwp=1.0,
        time_grid=time_grid,
    )
    base_cfg = SimulationConfig(
        pv_kwp=1.0,
        bat_kwh=0.0,
        heizstab_kw=heizstab_kw,
        battery=BatteryConfig(capacity_kwh=0.0, roundtrip_efficiency=bat_efficiency),
        ev=replace(ev_cfg_base, v2h_enabled=False),
        economics=economics,
    )
    return evaluate_optimization_grid(
        base_config=base_cfg,
        base_profiles=base_profiles,
        unit_pv_yield=base_profiles.pv_yield,
        pv_kwp_values=pv_kwp_values,
        bat_kwh_values=bat_kwh_values,
        v2h_options=v2h_options,
    )


# Seitenkonfiguration
st.set_page_config(
    page_title="PV- und Last-Simulation",
    page_icon=":material/solar_power:",
    layout="wide",
)

st.title("Energiesystem-Simulation (8760 Stunden)")
st.caption("Stündliche Jahresbilanzierung von Photovoltaik, Haushalt, KIA EV6, Klimatisierung, Speicher und Heizstab")


# ---------------------------------------------------------
# 1. Eingabeparameter (Seitenleiste)
# ---------------------------------------------------------
with st.sidebar:
    st.header("Anlagenparameter", divider="orange")
    pv_kwp = st.number_input("PV-Leistung (kWp)", min_value=0.0, max_value=100.0, value=15.0, step=1.0)
    bat_kwh = st.number_input("Batteriespeicher (kWh)", min_value=0.0, max_value=100.0, value=0.0, step=1.0)
    heizstab_kw = st.number_input("Heizstab Leistung (kW)", min_value=0.0, max_value=30.0, value=3.0, step=0.5)

    st.header("Verbrauchsdaten (Jahreswerte)", divider="blue")
    verbrauch_haushalt = st.number_input("Haushalt (kWh)", min_value=0, max_value=50000, value=5000, step=100)
    verbrauch_klima = st.number_input("Klimatisierung (kWh)", min_value=0, max_value=20000, value=1000, step=100)

    st.header("Fahrzeugladung (KIA EV6)", divider="green")
    ev_km_monat = st.number_input(
        "Fahrleistung (km/Monat)",
        min_value=0,
        max_value=10000,
        value=int(DEFAULT_EV_KM_PER_MONTH),
        step=50,
    )
    ev_kwh_100km = st.number_input(
        "Verbrauch (kWh/100 km)",
        min_value=0.0,
        max_value=60.0,
        value=DEFAULT_EV_KWH_PER_100KM,
        step=0.5,
    )
    verbrauch_ev = calculate_ev_annual_kwh(ev_km_monat, ev_kwh_100km)
    st.caption(f"Jahresfahrverbrauch: **{format_de(verbrauch_ev)} kWh/a** (ab Akku / DC)")

    ev_days = st.multiselect(
        "Lade-/Anstecktage",
        WEEKDAYS,
        default=["Samstag", "Sonntag"],
        help="Bei Start > Ende (z. B. 20–13 Uhr) reicht die Ansteckzeit über Mitternacht bis zum Folgetag.",
    )
    if verbrauch_ev > 0 and not ev_days:
        st.warning("Bitte mindestens einen Lade-/Anstecktag auswählen, sonst kann das EV nicht geladen werden.")
    col_ev1, col_ev2 = st.columns(2)
    with col_ev1:
        ev_start = st.number_input("Start Uhrzeit", min_value=0, max_value=23, value=20)
    with col_ev2:
        ev_end = st.number_input("Ende Uhrzeit", min_value=0, max_value=23, value=13)

    ev_bat_kwh = st.number_input(
        "EV-Batterie (kWh)",
        min_value=0.0,
        max_value=150.0,
        value=DEFAULT_EV_BATTERY_KWH,
        step=1.0,
    )
    v2h_enabled = st.checkbox(
        "V2H aktivieren (KIA speist Hausnetz)",
        value=False,
        disabled=(ev_bat_kwh <= 0.0),
        help="Erlaubt die Rückspeisung aus dem EV-Akku ins Hausnetz oberhalb der Mobilitätsreserve.",
    )
    v2h_active = bool(v2h_enabled and ev_bat_kwh > 0.0)

    def _clamp_ev_soc_bounds() -> None:
        if st.session_state.get("ev_max_soc_pct", 80) < st.session_state.get("ev_min_soc_pct", 30):
            st.session_state["ev_max_soc_pct"] = st.session_state["ev_min_soc_pct"]

    if "ev_min_soc_pct" not in st.session_state:
        st.session_state["ev_min_soc_pct"] = int(DEFAULT_EV_MIN_SOC_PCT)
    if "ev_max_soc_pct" not in st.session_state:
        st.session_state["ev_max_soc_pct"] = int(DEFAULT_EV_MAX_SOC_PCT)

    with st.expander("Erweiterte Speicher- & EV-Parameter", expanded=False):
        ev_min_soc = st.slider(
            "Min-SoC Mobilitätsreserve (%)",
            min_value=0,
            max_value=90,
            step=5,
            key="ev_min_soc_pct",
            on_change=_clamp_ev_soc_bounds,
        )
        ev_max_soc = st.slider(
            "Max-SoC Laden (%)",
            min_value=ev_min_soc,
            max_value=100,
            step=5,
            key="ev_max_soc_pct",
        )
        ev_charge_kw = st.number_input(
            "EV-Ladeleistung (kW)",
            min_value=1.0,
            max_value=22.0,
            value=DEFAULT_EV_CHARGE_KW,
            step=0.5,
        )
        ev_v2h_kw = st.number_input(
            "V2H-Entladeleistung (kW)",
            min_value=0.5,
            max_value=22.0,
            value=DEFAULT_EV_V2H_DISCHARGE_KW,
            step=0.5,
        )
        eff_pct = st.slider(
            "Speicher-/EV-Wirkungsgrad (%)",
            min_value=50,
            max_value=100,
            value=int(DEFAULT_BAT_ROUNDTRIP_EFFICIENCY * 100),
            step=1,
        )

    st.header("Klima / Zuheizung", divider="violet")
    monat_anwesenheit = {}
    with st.expander("Anwesenheit pro Monat (%)", expanded=False):
        for m_name in MONTH_NAMES:
            monat_anwesenheit[m_name] = st.slider(
                m_name,
                min_value=0,
                max_value=100,
                value=DEFAULT_PRESENCE[m_name],
                step=5,
            )

    st.header("Wirtschaftlichkeit", divider="gray")
    auto_cost = st.toggle("Kosten automatisch berechnen", value=True)
    if auto_cost:
        pv_cost_kwp = st.number_input(
            "PV-Preis (€/kWp)",
            min_value=0.0,
            max_value=5000.0,
            value=DEFAULT_PV_COST_PER_KWP_EUR,
            step=50.0,
        )
        bat_cost_kwh = st.number_input(
            "Speicher-Preis (€/kWh)",
            min_value=0.0,
            max_value=3000.0,
            value=DEFAULT_BATTERY_COST_PER_KWH_EUR,
            step=25.0,
        )
        with st.expander("Weitere Kostensätze", expanded=False):
            pv_base_cost = st.number_input(
                "PV-Grundkosten (€)",
                min_value=0.0,
                max_value=50000.0,
                value=DEFAULT_PV_BASE_COST_EUR,
                step=250.0,
            )
            heizstab_cost = st.number_input(
                "Heizstab-Kosten (€)",
                min_value=0.0,
                max_value=20000.0,
                value=DEFAULT_HEIZSTAB_COST_EUR,
                step=100.0,
            )
            v2h_wallbox_cost = st.number_input(
                "V2H-Wallbox-Aufpreis (€)",
                min_value=0.0,
                max_value=20000.0,
                value=DEFAULT_V2H_WALLBOX_COST_EUR,
                step=250.0,
            )
        manual_invest = 14500.0
    else:
        manual_invest = float(
            st.number_input("Investitionskosten (€)", min_value=0, max_value=500000, value=14500, step=500)
        )
        pv_cost_kwp = DEFAULT_PV_COST_PER_KWP_EUR
        bat_cost_kwh = DEFAULT_BATTERY_COST_PER_KWH_EUR
        pv_base_cost = DEFAULT_PV_BASE_COST_EUR
        heizstab_cost = DEFAULT_HEIZSTAB_COST_EUR
        v2h_wallbox_cost = DEFAULT_V2H_WALLBOX_COST_EUR

    strompreis = st.number_input("Netzstrompreis (€/kWh)", min_value=0.0, max_value=2.0, value=0.35, step=0.01)
    einspeiseverguetung = st.number_input(
        "Einspeisevergütung (€/kWh)",
        min_value=0.0,
        max_value=1.0,
        value=DEFAULT_FEED_IN_TARIFF_EUR_KWH,
        step=0.005,
        format="%.3f",
    )
    zinssatz_pct = st.number_input(
        "Zinssatz (% p.a.)",
        min_value=0.0,
        max_value=20.0,
        value=3.0,
        step=0.25,
        help="Kalkulations- bzw. Finanzierungszinssatz für Amortisation & Kapitalwert (0 % = statisch).",
    )
    betrachtungszeitraum = int(
        st.number_input(
            "Betrachtungszeitraum (Jahre)",
            min_value=1,
            max_value=40,
            value=DEFAULT_ANALYSIS_YEARS,
            step=1,
        )
    )

    economics = EconomicsConfig(
        auto_cost_model=auto_cost,
        manual_investment_eur=manual_invest,
        pv_base_cost_eur=pv_base_cost,
        pv_cost_per_kwp_eur=pv_cost_kwp,
        battery_cost_per_kwh_eur=bat_cost_kwh,
        heizstab_cost_eur=heizstab_cost,
        v2h_wallbox_cost_eur=v2h_wallbox_cost,
        strompreis_eur_kwh=strompreis,
        einspeiseverguetung_eur_kwh=einspeiseverguetung,
        zinssatz_pct=zinssatz_pct,
        betrachtungszeitraum_jahre=betrachtungszeitraum,
    )
    bat_cfg = BatteryConfig(
        capacity_kwh=bat_kwh,
        roundtrip_efficiency=eff_pct / 100.0,
    )
    ev_cfg = EVConfig(
        battery_kwh=ev_bat_kwh,
        v2h_enabled=v2h_active,
        min_soc_pct=float(ev_min_soc),
        max_soc_pct=float(ev_max_soc),
        max_charge_kw=ev_charge_kw,
        max_v2h_discharge_kw=ev_v2h_kw,
        roundtrip_efficiency=eff_pct / 100.0,
    )
    if auto_cost:
        est_inv = calculate_investment(
            pv_kwp, bat_kwh, heizstab_kw, v2h_active, economics
        )
        st.caption(f"Berechnete Investition: **{format_de(est_inv)} €**")


# ---------------------------------------------------------
# 2. Dynamische Tabs: Simulation | Optimierung
# ---------------------------------------------------------
if verbrauch_ev > 0 and not ev_days:
    st.error("Bitte wähle in der Seitenleiste mindestens einen Lade-/Anstecktag für das EV aus.")
    st.stop()

tab_sim, tab_opt = st.tabs(["Simulation", "Optimierung"], on_change="rerun")

if tab_sim.open:
    with tab_sim:
        result = run_cached_simulation(
            verbrauch_haushalt=verbrauch_haushalt,
            verbrauch_ev=verbrauch_ev,
            ev_days=tuple(ev_days),
            ev_start=ev_start,
            ev_end=ev_end,
            verbrauch_klima=verbrauch_klima,
            monat_anwesenheit_items=tuple(monat_anwesenheit.items()),
            pv_kwp=pv_kwp,
            bat_cfg=bat_cfg,
            ev_cfg=ev_cfg,
            heizstab_kw=heizstab_kw,
            economics=economics,
        )
        kpis = result.kpis
        df = result.df

        if kpis.ev_unmet_drive_kwh > 1e-6:
            st.warning(
                f"Achtung: **{format_de(kpis.ev_unmet_drive_kwh, 1)} kWh** Fahrstrom konnten "
                "mit der aktuellen EV-Batterie/Ladekonfiguration nicht gedeckt werden."
            )

        # ---------------------------------------------------------
        # 3. Kennzahlen & KPI Dashboard (2 Zeilen à 3 Karten)
        # ---------------------------------------------------------
        row1_col1, row1_col2, row1_col3 = st.columns(3)

        with row1_col1:
            with st.container(border=True):
                st.metric("PV-Ertrag", f"{format_de(kpis.sum_erzeugung)} kWh")
                st.caption(f"Eigenverbrauchsquote: {format_de(kpis.eigenverbrauchsquote_pct, 1)} %")

        with row1_col2:
            with st.container(border=True):
                st.metric("Gesamtverbrauch", f"{format_de(kpis.sum_verbrauch)} kWh")
                v2h_info = (
                    f" · V2H: {format_de(kpis.sum_v2h_entladung)} kWh"
                    if kpis.sum_v2h_entladung > 0
                    else ""
                )
                st.caption(f"Autarkiegrad: {format_de(kpis.autarkiegrad_pct, 1)} %{v2h_info}")

        with row1_col3:
            with st.container(border=True):
                st.metric("Netzbezug", f"{format_de(kpis.sum_netzbezug)} kWh")
                st.caption(
                    f"Einspeisung: {format_de(kpis.sum_netzeinspeisung)} kWh · "
                    f"Vergütung: {format_de(kpis.einspeiseverguetung_eur, 0)} €/a"
                )

        row2_col1, row2_col2, row2_col3 = st.columns(3)

        with row2_col1:
            with st.container(border=True):
                st.metric("Heizstab-Nutzung", f"{format_de(kpis.sum_heizstab)} kWh")
                st.caption(
                    f"Ersparnis: {format_de(kpis.ersparnis_heizstab_eur, 2)} €/a "
                    f"(Bonus: {format_de(economics.heizstab_bonus_eur_kwh, 2)} €/kWh)"
                )

        with row2_col2:
            with st.container(border=True):
                amort_text = (
                    f"{format_de(kpis.amortisation_jahre, 1)} Jahre"
                    if kpis.amortisation_jahre is not None
                    else "Nicht erreicht"
                )
                st.metric("Amortisation", amort_text)
                if zinssatz_pct > 0 and kpis.amortisation_statisch_jahre is not None:
                    st.caption(
                        f"Invest.: {format_de(kpis.investition_eur)} € · "
                        f"stat.: {format_de(kpis.amortisation_statisch_jahre, 1)} J."
                    )
                else:
                    st.caption(f"Invest.: {format_de(kpis.investition_eur)} €")

        with row2_col3:
            with st.container(border=True):
                st.metric(
                    f"Kapitalwert ({kpis.betrachtungszeitraum_jahre} J.)",
                    f"{format_de(kpis.npv_eur)} €",
                )
                st.caption(f"Rückfluss: {format_de(kpis.gesamt_ersparnis_eur)} €/a")

        # ---------------------------------------------------------
        # 4. Detailansicht & Monatsbilanz
        # ---------------------------------------------------------
        @st.fragment
        def render_detail_energy_flow(
            df_result,
            bat_kwh_value: float,
            ev_bat_kwh_value: float,
            v2h_value: bool,
        ) -> None:
            st.subheader("Energieflüsse im Detail", divider="gray")

            woche_start = st.slider(
                "Starttag für die 7-Tage-Detailansicht (Tag 0 = 01. Jan)",
                min_value=0,
                max_value=358,
                value=150,
                key="detail_start_day",
            )

            fig = create_detail_energy_flow_chart(
                df=df_result,
                start_day=woche_start,
                days_count=7,
                bat_kwh=bat_kwh_value,
                ev_bat_kwh=ev_bat_kwh_value,
                v2h_enabled=v2h_value,
            )

            st.plotly_chart(fig, key="detail_chart")

        render_detail_energy_flow(df, bat_kwh, ev_bat_kwh, v2h_active)

        st.subheader("Monatsbilanz: Verbrauchsdeckung & Netzbezug", divider="gray")
        fig_monthly = create_monthly_balance_chart(df)
        st.plotly_chart(fig_monthly, key="monthly_chart")

if tab_opt.open:
    with tab_opt:
        st.subheader("Automatische Parameter-Optimierung", divider="gray")
        if not auto_cost:
            st.info(
                "Hinweis: Die automatische Kostenberechnung ist in der Seitenleiste deaktiviert – "
                "alle Varianten (inkl. V2H-Wallbox-Aufpreis) werden mit den manuellen Festkosten verglichen."
            )

        goal_options: dict[str, OptimizationGoal] = {
            "Max. Kapitalwert (NPV)": "npv",
            "Kürzeste dynamische Amortisation": "amortisation",
            "Minimaler Netzbezug": "min_netzbezug",
        }
        c_opt1, c_opt2, c_opt3 = st.columns(3)
        with c_opt1:
            goal_label = st.selectbox(
                "Optimierungsziel",
                list(goal_options.keys()),
                index=0,
                key="opt_goal",
            )
            goal = goal_options[goal_label]
        with c_opt2:
            use_budget = st.checkbox("Budgetlimit aktivieren", value=False, key="opt_use_budget")
            budget_limit = (
                float(
                    st.number_input(
                        "Max. Budget (€)",
                        min_value=0,
                        max_value=500000,
                        value=30000,
                        step=1000,
                        key="opt_budget",
                    )
                )
                if use_budget
                else None
            )
        with c_opt3:
            opt_pv_range = st.slider(
                "PV-Bereich (kWp)",
                min_value=2.5,
                max_value=35.0,
                value=(5.0, 25.0),
                step=2.5,
                key="opt_pv_range",
            )
            opt_bat_range = st.slider(
                "Hausspeicher-Bereich (kWh)",
                min_value=0.0,
                max_value=30.0,
                value=(0.0, 20.0),
                step=2.5,
                key="opt_bat_range",
            )

        def _range_tuple(start: float, end: float, step: float) -> tuple[float, ...]:
            count = int(round((end - start) / step))
            return tuple(round(start + idx * step, 4) for idx in range(count + 1))

        pv_values = _range_tuple(opt_pv_range[0], opt_pv_range[1], 2.5)
        bat_values = _range_tuple(opt_bat_range[0], opt_bat_range[1], 2.5)
        v2h_options = (False, True) if ev_bat_kwh > 0.0 else (False,)

        with st.spinner(f"Berechne {len(pv_values) * len(bat_values) * len(v2h_options)} Varianten..."):
            raw_opt_table = run_cached_optimization_table(
                verbrauch_haushalt=verbrauch_haushalt,
                verbrauch_ev=verbrauch_ev,
                ev_days=tuple(ev_days),
                ev_start=ev_start,
                ev_end=ev_end,
                verbrauch_klima=verbrauch_klima,
                monat_anwesenheit_items=tuple(monat_anwesenheit.items()),
                bat_efficiency=eff_pct / 100.0,
                ev_cfg_base=replace(ev_cfg, v2h_enabled=False),
                heizstab_kw=heizstab_kw,
                economics=economics,
                pv_kwp_values=pv_values,
                bat_kwh_values=bat_values,
                v2h_options=v2h_options,
            )
        opt_res = build_optimization_result(
            raw_table=raw_opt_table,
            goal=goal,
            budget_limit_eur=budget_limit,
        )

        if opt_res.best_overall is None:
            st.warning(
                "Keine gültige Variante gefunden (z. B. Budgetlimit zu niedrig oder "
                "keine Variante amortisiert sich)."
            )
        else:
            best = opt_res.best_overall
            st.markdown("### Beste Empfehlung")
            b1, b2, b3, b4 = st.columns(4)
            with b1:
                with st.container(border=True):
                    st.metric("Optimale PV", f"{format_de(best['pv_kwp'], 1)} kWp")
                    st.caption(f"Speicher: {format_de(best['bat_kwh'], 1)} kWh")
            with b2:
                with st.container(border=True):
                    st.metric("KIA-V2H", "Ja" if bool(best["v2h_enabled"]) else "Nein")
                    st.caption(f"V2H-Nutzung: {format_de(best['sum_v2h_entladung'])} kWh/a")
            with b3:
                with st.container(border=True):
                    st.metric("Kapitalwert", f"{format_de(best['npv_eur'])} €")
                    amort_b = (
                        f"{format_de(best['amortisation_jahre'], 1)} J."
                        if pd.notna(best["amortisation_jahre"])
                        else "Nicht erreicht"
                    )
                    st.caption(f"Invest.: {format_de(best['investition_eur'])} € · Amort.: {amort_b}")
            with b4:
                with st.container(border=True):
                    st.metric("Netzbezug", f"{format_de(best['sum_netzbezug'])} kWh/a")
                    st.caption(f"Autarkie: {format_de(best['autarkiegrad_pct'], 1)} %")

            if opt_res.best_without_v2h is not None and opt_res.best_with_v2h is not None:
                st.markdown("### Direktvergleich: Ohne V2H vs. mit KIA-V2H")
                w_off = opt_res.best_without_v2h
                w_on = opt_res.best_with_v2h
                amort_off = (
                    f"{format_de(w_off['amortisation_jahre'], 1)} J."
                    if pd.notna(w_off["amortisation_jahre"])
                    else "Nicht erreicht"
                )
                amort_on = (
                    f"{format_de(w_on['amortisation_jahre'], 1)} J."
                    if pd.notna(w_on["amortisation_jahre"])
                    else "Nicht erreicht"
                )
                cmp1, cmp2 = st.columns(2)
                with cmp1:
                    with st.container(border=True):
                        st.markdown("**Beste Lösung ohne V2H**")
                        st.write(
                            f"PV **{format_de(w_off['pv_kwp'], 1)} kWp** · "
                            f"Speicher **{format_de(w_off['bat_kwh'], 1)} kWh** · "
                            f"Invest. **{format_de(w_off['investition_eur'])} €**"
                        )
                        st.write(
                            f"Kapitalwert: **{format_de(w_off['npv_eur'])} €** · "
                            f"Amort.: **{amort_off}** · "
                            f"Netzbezug: **{format_de(w_off['sum_netzbezug'])} kWh/a**"
                        )
                with cmp2:
                    with st.container(border=True):
                        st.markdown("**Beste Lösung mit KIA-V2H**")
                        npv_delta = float(w_on["npv_eur"]) - float(w_off["npv_eur"])
                        grid_delta = float(w_on["sum_netzbezug"]) - float(w_off["sum_netzbezug"])
                        st.write(
                            f"PV **{format_de(w_on['pv_kwp'], 1)} kWp** · "
                            f"Speicher **{format_de(w_on['bat_kwh'], 1)} kWh** · "
                            f"Invest. **{format_de(w_on['investition_eur'])} €**"
                        )
                        st.write(
                            f"Kapitalwert: **{format_de(w_on['npv_eur'])} €** "
                            f"({format_de_signed(npv_delta)} €) · "
                            f"Amort.: **{amort_on}** · "
                            f"Netzbezug: **{format_de(w_on['sum_netzbezug'])} kWh/a** "
                            f"({format_de_signed(grid_delta)} kWh)"
                        )
            elif ev_bat_kwh > 0.0 and opt_res.best_without_v2h is not None and opt_res.best_with_v2h is None:
                st.info(
                    "Direktvergleich: Keine V2H-Variante erfüllt das aktuelle Budgetlimit "
                    "bzw. die Amortisationsbedingung."
                )

            metric_meta = {
                "npv": ("npv_eur", "Kapitalwert (€)", True, "{:.0f}"),
                "amortisation": ("amortisation_jahre", "Amortisation (J.)", False, "{:.1f}"),
                "min_netzbezug": ("sum_netzbezug", "Netzbezug (kWh)", False, "{:.0f}"),
            }
            m_col, m_label, m_higher, m_fmt = metric_meta[goal]

            hm1, hm2 = st.columns(2)
            with hm1:
                fig_hm_off = create_optimization_heatmap(
                    opt_res.table, False, m_col, m_label, higher_is_better=m_higher, value_format=m_fmt
                )
                st.plotly_chart(fig_hm_off, key="heatmap_no_v2h")
            with hm2:
                if ev_bat_kwh > 0.0:
                    fig_hm_on = create_optimization_heatmap(
                        opt_res.table, True, m_col, m_label, higher_is_better=m_higher, value_format=m_fmt
                    )
                    st.plotly_chart(fig_hm_on, key="heatmap_v2h")
                else:
                    st.info("EV-Batterie ist 0 kWh – V2H-Heatmap nicht verfügbar.")

            st.markdown("### Top-10-Varianten")
            top10 = opt_res.eligible_table.head(10).copy()
            st.dataframe(
                top10,
                width="stretch",
                hide_index=True,
                column_config={
                    "pv_kwp": st.column_config.NumberColumn("PV (kWp)", format="%.1f"),
                    "bat_kwh": st.column_config.NumberColumn("Speicher (kWh)", format="%.1f"),
                    "v2h_enabled": st.column_config.CheckboxColumn("V2H"),
                    "investition_eur": st.column_config.NumberColumn("Investition (€)", format="%.0f"),
                    "npv_eur": st.column_config.NumberColumn("Kapitalwert (€)", format="%.0f"),
                    "amortisation_jahre": st.column_config.NumberColumn("Amort. (J.)", format="%.1f"),
                    "sum_netzbezug": st.column_config.NumberColumn("Netzbezug (kWh)", format="%.0f"),
                    "autarkiegrad_pct": st.column_config.NumberColumn("Autarkie (%)", format="%.1f"),
                    "gesamt_ersparnis_eur": st.column_config.NumberColumn("Rückfluss (€/a)", format="%.0f"),
                    "sum_v2h_entladung": st.column_config.NumberColumn("V2H (kWh/a)", format="%.0f"),
                },
            )
