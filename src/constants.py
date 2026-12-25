"""
Konstanten und Standardprofile für die PV- und Last-Simulation.
"""

HOURS_PER_YEAR = 8760
DAYS_PER_YEAR = 365
SPECIFIC_PV_YIELD_KWH_PER_KWP = 850.0

# Wirtschaftliche Standardparameter (editierbar in der UI)
DEFAULT_PV_BASE_COST_EUR = 2500.0
DEFAULT_PV_COST_PER_KWP_EUR = 1100.0
DEFAULT_BATTERY_COST_PER_KWH_EUR = 450.0
DEFAULT_HEIZSTAB_COST_EUR = 800.0
DEFAULT_V2H_WALLBOX_COST_EUR = 4500.0
DEFAULT_FEED_IN_TARIFF_EUR_KWH = 0.078
DEFAULT_ANALYSIS_YEARS = 20

# EV-Standardwerte (KIA EV6)
DEFAULT_EV_KM_PER_MONTH = 800.0
DEFAULT_EV_KWH_PER_100KM = 23.5
DEFAULT_EV_BATTERY_KWH = 88.0
DEFAULT_EV_MIN_SOC_PCT = 30.0
DEFAULT_EV_MAX_SOC_PCT = 80.0
DEFAULT_EV_CHARGE_KW = 11.0
DEFAULT_EV_V2H_DISCHARGE_KW = 3.6
DEFAULT_EV_ROUNDTRIP_EFFICIENCY = 0.90

# Hausspeicher-Standardwerte
DEFAULT_BAT_ROUNDTRIP_EFFICIENCY = 0.90
DEFAULT_BAT_C_RATE = 0.5

# Heizstab-Tagesgrenzen (Richtwerte 2-Personen-Haushalt, Detailparametrierung in Version 2)
DEFAULT_HEIZSTAB_MAX_KWH_DAY_SOMMER = 5.0
DEFAULT_HEIZSTAB_MAX_KWH_DAY_WINTER = 12.0

MONTH_NAMES = [
    "Januar", "Februar", "März", "April", "Mai", "Juni",
    "Juli", "August", "September", "Oktober", "November", "Dezember"
]

MONTH_DAYS = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]

WEEKDAYS = [
    "Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"
]

DEFAULT_PRESENCE = {
    "Januar": 45,
    "Februar": 45,
    "März": 45,
    "April": 0,
    "Mai": 100,
    "Juni": 100,
    "Juli": 100,
    "August": 100,
    "September": 100,
    "Oktober": 45,
    "November": 45,
    "Dezember": 45,
}

# Standardlastprofil BDEW H0 (Stundenwerte 0..23 für Jahreszeiten und Tagestypen)
H0_PATTERNS = {
    'winter': {
        'werktag': [1.8, 1.4, 1.2, 1.1, 1.2, 1.7, 2.8, 3.8, 3.6, 3.2, 3.0, 3.2, 3.1, 2.9, 2.8, 3.2, 4.2, 5.0, 4.8, 4.2, 3.5, 2.8, 2.2, 1.9],
        'samstag': [2.0, 1.5, 1.3, 1.2, 1.2, 1.4, 1.9, 2.7, 3.4, 3.8, 4.0, 4.1, 3.9, 3.5, 3.2, 3.2, 3.8, 4.5, 4.4, 4.0, 3.5, 2.9, 2.4, 2.0],
        'sonntag': [2.0, 1.5, 1.3, 1.1, 1.1, 1.2, 1.5, 2.0, 2.8, 3.6, 4.1, 4.3, 4.2, 3.8, 3.4, 3.3, 3.7, 4.3, 4.3, 3.9, 3.4, 2.8, 2.3, 1.9]
    },
    'sommer': {
        'werktag': [1.4, 1.1, 1.0, 0.9, 1.0, 1.4, 2.2, 2.8, 2.6, 2.5, 2.5, 2.7, 2.6, 2.4, 2.3, 2.5, 3.0, 3.4, 3.5, 3.3, 3.0, 2.5, 1.9, 1.5],
        'samstag': [1.6, 1.2, 1.0, 0.9, 0.9, 1.1, 1.5, 2.0, 2.6, 3.0, 3.2, 3.3, 3.1, 2.8, 2.6, 2.6, 2.9, 3.2, 3.3, 3.2, 2.9, 2.5, 2.0, 1.6],
        'sonntag': [1.6, 1.2, 1.0, 0.9, 0.9, 1.0, 1.2, 1.6, 2.2, 2.8, 3.2, 3.4, 3.3, 3.0, 2.7, 2.6, 2.8, 3.2, 3.3, 3.1, 2.8, 2.4, 1.9, 1.5]
    },
    'uebergang': {
        'werktag': [1.6, 1.2, 1.1, 1.0, 1.1, 1.5, 2.5, 3.3, 3.1, 2.8, 2.7, 2.9, 2.8, 2.6, 2.5, 2.8, 3.6, 4.2, 4.1, 3.7, 3.2, 2.6, 2.0, 1.7],
        'samstag': [1.8, 1.3, 1.1, 1.0, 1.0, 1.2, 1.7, 2.3, 3.0, 3.4, 3.6, 3.7, 3.5, 3.1, 2.9, 2.9, 3.3, 3.8, 3.8, 3.6, 3.2, 2.7, 2.2, 1.8],
        'sonntag': [1.8, 1.3, 1.1, 1.0, 1.0, 1.1, 1.3, 1.8, 2.5, 3.2, 3.6, 3.8, 3.7, 3.4, 3.0, 2.9, 3.2, 3.7, 3.8, 3.5, 3.1, 2.6, 2.1, 1.7]
    }
}
