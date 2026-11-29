"""Constants for the Vitocal Optolink integration."""

from __future__ import annotations

from dataclasses import dataclass

DOMAIN = "vitocal_optolink"

CONF_BASE_PATH = "base_path"
CONF_TOKEN = "token"
CONF_SCAN_INTERVAL = "scan_interval"
CONF_WRITE_DELAY = "write_delay"

DEFAULT_NAME = "Vitocal 200-A"
DEFAULT_PORT = 5000
DEFAULT_BASE_PATH = "/api/vcontrol/"
DEFAULT_SCAN_INTERVAL = 60  # seconds; one /commands/all takes about 7 s
MIN_SCAN_INTERVAL = 30
MAX_SCAN_INTERVAL = 3600
# seconds to wait for further changes of a setpoint before writing it (0 = write at once);
# clicking the arrows of a number box sends one value per click
DEFAULT_WRITE_DELAY = 3
MAX_WRITE_DELAY = 30

# data types of pyvcontrol written as numbers (pyvcontrol.viControl.NUMERIC_TYPES)
NUMERIC_TYPES = {"IS10", "IU10", "IUNON", "IU3600"}

# options of enum sensors: API values (pyvcontrol.viData) in lower case, as HA requires for
# translation keys of states (OFF -> off, HEATING_WW -> heating_ww, On -> on)
ENUM_OPTIONS = {
    "BA": ["off", "ww", "heating_ww"],
    "OO": ["off", "manual", "on"],
}


@dataclass(frozen=True)
class CommandHints:
    """Presentation of one API command in Home Assistant.

    Names follow the YAML REST sensors used before, so the entity ids stay the same
    (device "Vitocal 200-A" + name "Außentemperatur" -> sensor.vitocal_200_a_aussentemperatur).
    """

    name: str
    diagnostic: bool = False
    icon: str | None = None
    precision: int | None = None
    unit: str | None = None  # overrides the unit of the API
    no_device_class: bool = False  # e.g. offsets in K that must not be converted like temperatures
    step: float | None = None  # number entities
    enabled: bool = True


COMMAND_HINTS: dict[str, CommandHints] = {
    "Aussentemperatur": CommandHints("Außentemperatur", precision=1),
    "WWTemperatur_oben": CommandHints("Warmwassertemp oben", precision=1),
    "Verdichter_Leistung": CommandHints("Verdichterleistung", precision=0),
    "VorlauftempSollHK1": CommandHints("Vorlauftemperatur Soll", precision=1),
    "VorlauftempSek": CommandHints("Vorlauftemperatur", precision=1),
    "RuecklauftempSek": CommandHints("Rücklauftemperatur", precision=1),
    "VorlauftempPrim": CommandHints("Vorlauf Primär", precision=1),
    "RuecklauftempPrim": CommandHints("Rücklauf Primär", precision=1),
    "Sekundaerpumpe": CommandHints("Sekundärpumpe", icon="mdi:pump", precision=0),
    "Primaerquelle": CommandHints("Primärquelle", icon="mdi:fan", precision=0),
    "Warmwasserpumpe": CommandHints("Warmwasserpumpe", icon="mdi:pump", precision=0),
    "Verdichter": CommandHints("Leistungsanforderung", icon="mdi:heat-pump", precision=0),
    "Expansionsventil": CommandHints("Expansionsventil", icon="mdi:valve", precision=0, diagnostic=True),
    "FaktorEnergiebilanz": CommandHints("Faktor Energiebilanz", diagnostic=True, enabled=False),
    # rolling 12-month sums of the compressor (heating rod not included)
    "Heizwaerme": CommandHints("Heizwärme", icon="mdi:sigma", precision=1),
    "Heizenergie": CommandHints("Heizenergie", icon="mdi:sigma", precision=1),
    "WWwaerme12M": CommandHints("WW Wärme", icon="mdi:sigma", precision=1),
    "WWenergie12M": CommandHints("WW Energie", icon="mdi:sigma", precision=1),
    "EHeizung_Stufe1": CommandHints("Heizstab Stufe 1"),
    "EHeizung_Stufe2": CommandHints("Heizstab Stufe 2"),
    "Laufzeit_Verdichter": CommandHints("Laufzeit Verdichter", precision=1),
    "Laufzeit_EHeizung_Stufe1": CommandHints("Laufzeit Heizstab Stufe 1", precision=1),
    "Laufzeit_EHeizung_Stufe2": CommandHints("Laufzeit Heizstab Stufe 2", precision=1),
    "DruckSauggas": CommandHints("Sauggasdruck", precision=1, diagnostic=True),
    "DruckHeissgas": CommandHints("Heißgasdruck", precision=1, diagnostic=True),
    "TempSauggas": CommandHints("Sauggastemperatur", precision=1, diagnostic=True),
    "TempHeissgas": CommandHints("Heißgastemperatur", precision=1, diagnostic=True),
    "Jahresarbeitszahl": CommandHints("Jahresarbeitszahl", icon="mdi:gauge", precision=1),
    "JahresarbeitszahlHeizen": CommandHints("Jahresarbeitszahl Heizen", icon="mdi:gauge", precision=1),
    "JahresarbeitszahlWW": CommandHints("Jahresarbeitszahl Warmwasser", icon="mdi:gauge", precision=1),
    "Betriebsmodus": CommandHints("Betriebsmodus", icon="mdi:heat-pump-outline"),
    "WWeinmal": CommandHints("Warmwasser einmalig", icon="mdi:water-boiler"),
    "SolltempWarmwasser": CommandHints("Warmwasser Soll", step=1),
    "RaumtempSollHK1": CommandHints("Raumtemperatur Soll HK1", step=1),
    "HKLNeigung": CommandHints("Heizkennlinie Neigung", icon="mdi:chart-line", step=0.1),
    "HKLNiveau": CommandHints("Heizkennlinie Niveau", icon="mdi:chart-line", unit="K", no_device_class=True, step=1),
    # 7304/7313, names from the parameter list of the Vitotronic 200 WO1C
    "Hysterese_Vorlauf_lowerLimit": CommandHints(
        "Hysterese Rücklauf Sekundärkreis", unit="K", no_device_class=True, diagnostic=True, precision=1
    ),
    "Hysterese_Vorlauf_upperLimit": CommandHints(
        "Hysterese Vorlauf Aus", unit="K", no_device_class=True, diagnostic=True, precision=1
    ),
    # weekly energy (function call 0xB800), Monday 00:00 until now
    "EnergieWoche_Heizen_Waerme": CommandHints("Wärme Heizen Woche", precision=1),
    "EnergieWoche_Heizen_Strom": CommandHints("Strom Heizen Woche", precision=1),
    "EnergieWoche_WW_Waerme": CommandHints("Wärme Warmwasser Woche", precision=1),
    "EnergieWoche_WW_Strom": CommandHints("Strom Warmwasser Woche", precision=1),
    "EnergieWoche_Gesamt_Waerme": CommandHints("Wärme gesamt Woche", precision=1),
    "EnergieWoche_Gesamt_Strom": CommandHints("Strom gesamt Woche", precision=1),
    "ArbeitszahlWoche_Heizen": CommandHints("Arbeitszahl Heizen Woche", icon="mdi:gauge", precision=2),
    "ArbeitszahlWoche_WW": CommandHints("Arbeitszahl Warmwasser Woche", icon="mdi:gauge", precision=2),
    "ArbeitszahlWoche_Gesamt": CommandHints("Arbeitszahl gesamt Woche", icon="mdi:gauge", precision=2),
}
