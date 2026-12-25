# Projektkontext – Photovoltaik-Simulation

Kompaktes Übergabedokument für den nahtlosen Wiedereinstieg in einer neuen Session.

---

## 1. Projektziel & Rahmendaten

- **Ziel:** Stündliche 8760-Stunden-Jahressimulation, Wirtschaftlichkeitsanalyse und automatische Parameter-Optimierung einer PV-Anlage zur Beantwortung der Frage: *Wie müssen PV-Leistung, Hausspeicher und optionales V2H dimensioniert werden, um ein wirtschaftliches und energetisches Optimum zu erreichen?*
- **Haushalts- & Fahrzeug-Rahmendaten:**
  - **2-Personen-Haushalt** (Standard: `5.000 kWh/a` Haushalt BDEW H0, `1.000 kWh/a` Klimatisierung/Zuheizung).
  - **KIA EV6:** `88 kWh` Batterie (User-Vorgabe, editierbar), `23,5 kWh/100 km`, `800 km/Monat` → **`2.256 kWh/a`** Fahrstrombedarf (DC ab Akku).
  - **Wirtschaftlichkeit (Defaults):** Strompreis `0,35 €/kWh`, Einspeisevergütung `0,078 €/kWh`, Zinssatz **`3,0 % p.a.`**, Betrachtungszeitraum `20 Jahre`, Heizstab-Bonus `0,10 €/kWh`, automatisches Kostenmodell (`2.500 €` PV-Grundkosten, `1.100 €/kWp`, `450 €/kWh` Speicher, `800 €` Heizstab, `4.500 €` V2H-Wallbox).

---

## 2. Aktueller Stand

- **Version 1 abgeschlossen** (alle 3 Entwicklungsstufen sequentiell umgesetzt, jeweils mit unabhängigem `strict-reviewer`-Gate geprüft und alle Blocker behoben):
  - **Stufe 1:** `PVYieldProvider`-Interface (PVGIS-vorbereitet), parametrisches Kosten-/NPV-Modell, EV-Berechnung aus `km/Monat × kWh/100 km`, 2-Achsen-Detailchart (inkl. Netzbezug) & Monatsbilanz.
  - **Stufe 2:** Physikalisches Hausspeicher- (`90 %`, `0,5 C`), Heizstab-Tagesgrenzen- (`5 / 12 kWh/Tag`) und KIA-EV6-V2H-Zustandsmodell (Mobilitätsreserve, Zwangsnachladung, `include_df=False`-Schnellmodus).
  - **Stufe 3:** Grid-Search-Optimierer (`PV × Hausspeicher × V2H`) mit dynamischem Tab `Optimierung`, Budgetlimit, V2H-Direktvergleich, 2D-Heatmaps und Top-10-Rangliste.
- **Tests:** **34 / 34 Unit- & Integrationstests grün** (~2,4 s).
- **GitHub-Repository (SSH):** `git@github.com:drarosegrit-cpu/Photovoltaik-Simulation.git` (Branch `main` → `origin/main`).
- **Beispiel-Ergebnis (Default-Einstellungen `Sa/So 20–13 Uhr`):**
  - Ohne V2H optimal (NPV): `25,0 kWp`, `7,5 kWh` Speicher, Investition `34.175 €`, Kapitalwert `+16.286 €`, Amortisation `12,2 J.`, Netzbezug `1.858 kWh/a` (`77,1 %` Autarkie).
  - Mit KIA-V2H optimal (NPV): `25,0 kWp`, `7,5 kWh` Speicher, Investition `38.675 €`, Kapitalwert `+11.802 €`, nur `11 kWh/a` V2H-Entladung (wegen geringer Ansteckzeit unter der Woche).

---

## 3. Architektur & Modulübersicht

| Datei | Aufgabe |
|---|---|
| `pv_simulation.py` | Streamlit-Dashboard, Sidebar, dynamische Tabs (`Simulation` \| `Optimierung`, `on_change="rerun"`), Caching & `@st.fragment` |
| `src/constants.py` | Jahres-/Kalender-/BDEW-H0-Profile sowie alle Standard- und Kostenwerte |
| `src/validation.py` | Gemeinsame Validierungshelfer (`bool`-, `NaN`/`inf`-, Bereichs- und Array-Prüfungen) |
| `src/pv_providers.py` | `PVYieldProvider`-Protocol, `SyntheticPVYieldProvider` (exakt `850 kWh/kWp`), `PVLocationConfig`, `PVGISYieldProvider` & `normalize_pvgis_hourly_series` |
| `src/economics.py` | `EconomicsConfig`, `calculate_investment`, numerisch stabile `calculate_dynamic_amortization` und `calculate_npv` |
| `src/profiles.py` | Schaltjahrsicheres `TimeGrid`, H0-, Klima-, Ansteck- (`ev_plugged`) und Fahrprofile (`ev_drive_kwh`) |
| `src/simulation.py` | `BatteryConfig`, `EVConfig`, `SimulationConfig`, physikalische 8760h-Zustandsmaschine (`run_simulation(..., include_df=True/False)`) |
| `src/optimizer.py` | `evaluate_optimization_grid`, `build_optimization_result`, `run_grid_optimization`, `sort_results_for_goal` |
| `src/visualization.py` | 2-Achsen-Detaildiagramm (tz-aware Zeitticks), Monatsbilanz-Balkenchart, 2D-Optimierungs-Heatmaps |
| `tests/test_stage1.py` | Tests für PV-Provider, Ökonomie, Profile, Schaltjahr, Timezone & Diagramme |
| `tests/test_stage2.py` | Tests für AC/DC-Energieerhaltung, Zero-PV-Baseline, V2H-Reserve, Heizstab-Monatswechsel & Randfälle |
| `tests/test_stage3.py` | Tests für Optimierer-Ziele, Tie-Breaking, Budget-Grenzen, Heatmap (`dropna=False`), Performance & `AppTest` |

---

## 4. Wichtige Bilanz- & Design-Invarianten (nicht brechen!)

1. **Stündliche Energieerhaltung:**
   - AC-Bus: `PV + Netzbezug + Bat_out + V2H_out == Verbrauch_Gesamt + Bat_in + Heizstab + Einspeisung` (`< 1e-9`).
   - DC-Speicher: `ΔSoC == eta * ΣLadung - ΣEntladung / eta` (Hausspeicher und EV).
   - Gleichzeitiges Laden und Entladen innerhalb desselben Speichers ist ausgeschlossen.
2. **Symmetrische Jahresend-EV-Bilanzierung:**
   - `ev_soc_delta_kwh = ev_soc_end - ev_reserve_kwh` geht mit Vorzeichen in `sum_verbrauch_ev_ac` ein → bei `pv_kwp = 0` gilt exakt `sum_netzbezug == sum_verbrauch` und `autarkiegrad_pct == 0`.
3. **Einheitliche Bilanzebene für `eigenverbrauchsquote_pct`:**
   - AC-Einspeiseebene analog HTW/PV*SOL: `(Direktverbrauch + Bat_in + EV_PV_in + Heizstab) / PV_Erzeugung`.
4. **Performance & Optimierer-Caching:**
   - `run_simulation(..., include_df=False)` nutzt Python-Listen + Skalar-Akkumulatoren (162 Varianten in < 2 s).
   - `pv_simulation.py` cacht nur die rohe Simulationstabelle (`run_cached_optimization_table`) **ohne** `goal`, `budget_limit_eur` und `ev_cfg.v2h_enabled`; Filterung und Ranking laufen sofort außerhalb des Caches.
5. **Top-10-Tabelle vs. Heatmap:**
   - `OptimizationResult.eligible_table` respektiert `budget_limit_eur` und schließt `pv_kwp == 0` bei `goal == "amortisation"` aus (für Empfehlungen & Top-10).
   - `OptimizationResult.table` enthält das volle Raster (für Heatmaps mit `dropna=False`, damit Achsen stabil bleiben).
6. **Zahlenformatierung:**
   - Durchgehend deutsche Formatierung über `format_de()` / `format_de_signed()` (ohne `-0,0`).

---

## 5. Betrieb & Arbeitskonventionen

- **App starten:** `.venv/bin/streamlit run pv_simulation.py --server.port 8501 --server.headless true`
  - Hinweis: `.venv/bin/*`-Shebangs wurden bereits von `Python_Projects` auf `PythonProjects` repariert.
- **Tests ausführen:** `.venv/bin/python -m unittest discover -s tests -v`
- **Streamlit-Version:** `1.61.1` — **kein `use_container_width`** verwenden (`width="stretch"`).
- **Git & Backups:** Projekt steht unter Git → **keine neuen `_archive/`-Ordner** anlegen.
- **Nächste Schritte:** siehe `TODO.md`.
