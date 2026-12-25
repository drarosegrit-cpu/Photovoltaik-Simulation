# TODO – Offene Punkte für Version 2

Stand: **Version 1 abgeschlossen** (`main`, 34/34 Tests grün).

---

## 1. Version 2 – Kernpunkte

- [ ] **PVGIS-Datenloader anbinden**
  - CSV-Import und/oder API-Abruf für `PVLocationConfig` (`latitude`, `longitude`, `tilt_deg`, `azimuth_deg`, `system_loss_pct`) an das bereits vorbereitete `PVYieldProvider`-Interface in `src/pv_providers.py` anschließen.
  - UI-Umschalter in `pv_simulation.py` (*Synthetisch* vs. *PVGIS*) inkl. hashbarer Provider-Konfiguration für `@st.cache_data` und Lade-Feedback (`st.container()` / `skeleton()` bzw. Spinner).
  - Hinweis: `PVGISYieldProvider` validiert bereits 8760-Stunden-Arrays (W/kWp → kWh/h); Azimut-Konvention gemäß PVGIS (`0° = Süd`, `-90° = Ost`, `+90° = West`).
- [ ] **Heizstab- & Warmwasser-Parametrierung (2-Personen-Haushalt)**
  - Einstellbare maximale Tageswärmemengen für Sommer und Winter/Übergang in der UI (aktuell fest als Defaults `5,0 kWh/Tag` Jun–Sep und `12,0 kWh/Tag` Okt–Mai in `src/constants.py` bzw. `SimulationConfig`).
  - Optional: Warmwasser-Pufferspeicher als thermisches Zustandsmodell (statt reinem Tagesdeckel).
  - Konfigurierbarer Wärmepreis/Ersparniswert `heizstab_bonus_eur_kwh` in der UI (derzeit fest `0,10 €/kWh` in `EconomicsConfig`).

---

## 2. Wirtschaftlichkeit & Modellverfeinerung

- [ ] **Dynamische 20-Jahres-Cashflow-Parameter**
  - Optionale jährliche Strompreissteigerung, PV-Degradation, Wartungskosten, Speicher-Ersatzinvestition sowie 20-Jahres-EEG-Einspeisevergütungsgrenze.
  - Aktuell rechnet `calculate_npv` und `calculate_dynamic_amortization` mit konstanten jährlichen Rückflüssen.
- [ ] **Getrennte Werktags-/Wochenend-Ansteckzeiten (KIA EV6)**
  - Unterschiedliche Lade-/Ansteckfenster für Werktage (z. B. Homeoffice) vs. Wochenende, um den realen Nutzen von V2H realistischer abbilden zu können.
  - Optionale gestrichelte Reserve-SoC-Linie (`ev_reserve_kwh`) auf der rechten Y-Achse im 7-Tage-Detaildiagramm.
- [ ] **Optionale Hausspeicher-Entladesperre bei EV-Netz-Zwangsladung**
  - Derzeit kann der Hausspeicher in derselben Stunde ins Haus entladen, in der das EV aus dem Netz bis zur Mobilitätsreserve nachlädt (bilanziell korrekt, regelungstechnisch optional sperrbar).
- [ ] **Reale Angebotswerte einpflegen**
  - Sobald konkrete Angebote vorliegen: Default-Werte für `PV-Preis (€/kWp)`, `Speicher-Preis (€/kWh)`, `PV-Grundkosten (€)`, `Heizstab-Kosten (€)` und `V2H-Wallbox-Aufpreis (€)` anpassen.
- [ ] **Monatsbilanz optional um Überschussverwendung ergänzen**
  - Optional darstellbare Aufschlüsselung von `Heizstab` und `Netzeinspeisung` im Monatsdiagramm (`create_monthly_balance_chart`).

---

## 3. Qualität & Hausputz

- [ ] **Erweiterter UI-/Browser-Test für den geöffneten Tab „Optimierung“**
  - Interaktive E2E-Prüfung von Zielwechsel, Budgetlimit, `auto_cost=False`, `ev_bat_kwh=0` und 1×1-Slider-Bereich direkt im geöffneten Tab (derzeit per `AppTest` primär Start & Tab-Existenz sowie komplette Logik in `tests/test_stage3.py` abgedeckt).
- [ ] **Lokale Vor-Git-Backups aufräumen (optional)**
  - Die historischen Ordner `_archive/`, `src/_archive/` und `.venv/**/_archive/` stehen bereits in `.gitignore` und können lokal gelöscht werden, sobald sie nicht mehr benötigt werden.
