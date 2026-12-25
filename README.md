# Photovoltaik-Simulation (8760 Stunden)

Interaktives **Streamlit-Dashboard** zur stündlichen Jahresbilanzierung, Wirtschaftlichkeitsanalyse und Parameter-Optimierung einer Photovoltaik-Anlage inklusive Haushalt, Klimatisierung/Zuheizung, Hausspeicher, Heizstab und Elektrofahrzeug (**KIA EV6** mit optionalem **Vehicle-to-Home / V2H**).

---

## Funktionsumfang

### 1. Physikalisches 8760-Stunden-Zustandsmodell
- **Haushalt (BDEW H0):** Stundenprofile nach Jahreszeit (*Winter*, *Sommer*, *Übergang*) und Tagestyp (*Werktag*, *Samstag*, *Sonntag*), korrekt ausgerichtet auf die realen Kalender-Wochentage.
- **Klima / Zuheizung:** Monatsweise Anwesenheitssteuerung (`0–100 %`).
- **Stationärer Hausspeicher:** Round-Trip-Wirkungsgrad (Standard `90 %`), C-Rate-Leistungsbegrenzung (Standard `0,5 C`) sowie getrennte Lade-/Entladebilanz.
- **Elektrofahrzeug (KIA EV6, Standard `88 kWh`):**
  - Fahrstrombedarf berechnet aus **`km/Monat × kWh/100 km`** (Standard: `800 km/Monat × 23,5 kWh/100 km = 2.256 kWh/a` ab Akku).
  - Ansteckzeiten inkl. Übermitternacht-Logik (z. B. `20:00–13:00 Uhr`).
  - **Mobilitätsreserve (`Min-SoC`)** und **`Max-SoC`**, konfigurierbare Lade- und V2H-Entladeleistung.
  - **Optionales V2H:** Rückspeisung aus dem Fahrzeugakku ins Hausnetz ausschließlich bei angestecktem Fahrzeug oberhalb der Mobilitätsreserve.
  - **Mobilitätssicherung:** Sinkt der Fahrzeug-SoC unter die Reserve, wird beim Anstecken automatisch aus dem Netz nachgeladen.
  - Sichtbare Warnung in der UI, falls Fahrstrom nicht gedeckt werden kann.
- **Heizstab:** Vorläufige Tagesgrenzen als Richtwert für einen 2-Personen-Haushalt (Standard: `5 kWh/Tag` Sommer Jun–Sep, `12 kWh/Tag` Okt–Mai).
- **Energieerhaltung:** Stündlich exakte Bilanzierung auf AC-Bus sowie DC-Speicherebene (Hausspeicher und EV).

### 2. Wirtschaftlichkeit & Kennzahlen
- **Parametrisches Kostenmodell** (umschaltbar auf manuellen Festpreis):
  - PV-Grundkosten, `€/kWp` PV, `€/kWh` Hausspeicher, Heizstab und optionaler V2H-Wallbox-Aufpreis.
- **Erlöse & Zielgrößen:**
  - Eingesparter Netzstrompreis (Standard: `0,35 €/kWh`)
  - Einspeisevergütung (Standard: `0,078 €/kWh`)
  - Heizstab-Bonus (Standard: `0,10 €/kWh`)
  - **Dynamische Amortisation** mit einstellbarem Zinssatz (Standard: **`3,0 % p.a.`**, `0 %` = statisch)
  - **Kapitalwert (NPV)** über einen konfigurierbaren Betrachtungszeitraum (Standard: `20 Jahre`)

### 3. Visualisierungen
- **7-Tage-Detaildiagramm (2 Y-Achsen):**
  - Linke Y-Achse (`kW`): PV-Ertrag, prominent hervorgehobener **Netzbezug**, Gesamtverbrauch, Speicher- und KIA-V2H-Entladung sowie über die Legende zuschaltbare Einzelverbräuche, Netzeinspeisung und Heizstab.
  - Rechte Y-Achse (`kWh`): Ladezustände (`Hausspeicher SoC`, `KIA EV-SoC`).
- **Monatsbilanz (Jan–Dez):** Gestapeltes Balkendiagramm (*Direktverbrauch PV*, *Hausspeicher-Entladung*, *KIA V2H-Entladung*, *Netzbezug*) plus monatlicher PV-Ertrag.

### 4. Automatische Parameter-Optimierung (Tab „Optimierung“)
- Schneller **Grid Search** über **PV-Leistung (`kWp`) × Hausspeicher (`kWh`) × V2H (`aus/an`)**.
- Wählbare Optimierungsziele:
  - **Max. Kapitalwert (NPV)**
  - **Kürzeste dynamische Amortisation** (schließt `pv_kwp = 0` sauber aus)
  - **Minimaler Netzbezug**
- Optionales **Budgetlimit (€)**, das Empfehlungen und Top-10-Rangliste strikt filtert.
- **Direktvergleich** (*Beste Lösung ohne V2H vs. mit KIA-V2H*), **2D-Heatmaps** mit deutscher Zahlenformatierung und **Top-10-Tabelle**.
- Lazy Execution über `st.tabs(..., on_change="rerun")` und separates Caching der rohen Simulationstabelle.

### 5. Vorbereitetes PVGIS-Interface
- `src/pv_providers.py` definiert das austauschbare `PVYieldProvider`-Protocol:
  - `SyntheticPVYieldProvider` (Standard, exakt normiert auf `850 kWh/kWp`).
  - `PVGISYieldProvider` & `PVLocationConfig` (PVGIS-Konvention inkl. `normalize_pvgis_hourly_series` für 8760-Stunden-Arrays in W/kWp).

---

## Schnellstart

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
streamlit run pv_simulation.py
```

Die Anwendung startet lokal unter `http://localhost:8501`.

---

## Projektstruktur

```text
pv_simulation.py        # Streamlit-Dashboard (Tabs: Simulation & Optimierung)
requirements.txt        # Python-Abhängigkeiten
src/
  constants.py          # Standardwerte, Kalender- & BDEW-H0-Profile
  validation.py         # Gemeinsame Eingabe- & Array-Validierung
  pv_providers.py       # PVYieldProvider-Interface (Synthetisch & PVGIS-Adapter)
  economics.py          # Kostenmodell, dynamische Amortisation, NPV
  profiles.py           # 8760h-Zeitgitter, Last-, Ansteck- & Fahrprofile
  simulation.py         # Physikalische 8760h-Bilanz- & Zustandsmaschine
  optimizer.py          # Grid-Search-Optimierung, Budgetfilter & Ranking
  visualization.py      # Plotly-Diagramme (Detail, Monatsbilanz, Heatmaps)
tests/
  test_stage1.py        # Tests für PV-Provider, Ökonomie, Profile, Diagramme
  test_stage2.py        # Tests für Physik, AC/DC-Erhaltung, V2H & Heizstab
  test_stage3.py        # Tests für Optimierer, Budget-Grenzen, Heatmap & AppTest
```

---

## Tests ausführen

```bash
.venv/bin/python -m unittest discover -s tests -v
```

---

## Geplant für Version 2
- Direkter **PVGIS-API-/CSV-Loader** für standortspezifische Wetter- und Einstrahlungsdaten.
- Detaillierte **Heizstab- und Warmwasser-Parametrierung** (z. B. nach Haushaltsgröße, Speichervolumen und Saisonalität).
