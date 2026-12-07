"""Reine Zeitplan- und Regel-Logik (ohne Netzwerk), damit sie sich gut testen lässt."""

from __future__ import annotations

import ipaddress
import re
from datetime import datetime, time

TAGE = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]

# Markierungen, zwischen denen Sperrstunde die AdGuard-Regeln verwaltet.
# Alles außerhalb dieses Blocks bleibt unangetastet.
BLOCK_ANFANG = "! >>> sperrstunde – automatisch verwaltet, bitte nicht von Hand ändern"
BLOCK_ENDE = "! <<< sperrstunde"

_DOMAIN_RE = re.compile(r"^(?=.{1,253}$)([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")
_ZEIT_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


# ------------------------------------------------------------------ Prüfen / Aufräumen
def domain_normalisieren(eingabe: str) -> str:
    """'https://www.Kleinanzeigen.de/s-foo' -> 'kleinanzeigen.de'"""
    d = eingabe.strip().lower()
    d = re.sub(r"^[a-z]+://", "", d)
    d = d.split("/")[0].split("?")[0].split(":")[0]
    d = d.lstrip("*.").removeprefix("||").rstrip("^")
    if d.startswith("www."):
        d = d[4:]
    return d


def domain_gueltig(d: str) -> bool:
    return bool(_DOMAIN_RE.match(d))


def zeit_gueltig(z: str) -> bool:
    return bool(_ZEIT_RE.match(z or ""))


def _zeit(z: str) -> time:
    h, m = z.split(":")
    return time(int(h), int(m))


# ------------------------------------------------------------------ Zeitplan
def fenster_aktiv(fenster: dict, jetzt: datetime) -> bool:
    """
    Ein Zeitfenster: {"tage": [0..6], "von": "18:00", "bis": "06:00"}
    Tage = Wochentag, an dem die Sperre BEGINNT (0 = Montag).
    von < bis  -> innerhalb eines Tages
    von >= bis -> über Mitternacht bis zum Folgetag (von == bis = 24 Stunden)
    """
    tage = set(fenster.get("tage", []))
    von, bis = _zeit(fenster["von"]), _zeit(fenster["bis"])
    t = jetzt.time().replace(second=0, microsecond=0)
    heute = jetzt.weekday()
    gestern = (heute - 1) % 7
    if von < bis:
        return heute in tage and von <= t < bis
    return (heute in tage and t >= von) or (gestern in tage and t < bis)


def regel_aktiv(regel: dict, jetzt: datetime) -> bool:
    if not regel.get("aktiv", True):
        return False
    pause = regel.get("pausiert_bis")
    if pause and jetzt < datetime.fromisoformat(pause):
        return False
    return any(fenster_aktiv(f, jetzt) for f in regel.get("zeitfenster", []))


# ------------------------------------------------------------------ AdGuard-Regeln erzeugen
def _client_wert(c: str) -> str:
    c = c.strip()
    try:
        ipaddress.ip_network(c, strict=False)
        return c  # IP / CIDR ohne Anführungszeichen
    except ValueError:
        return "'" + c.replace("\\", "\\\\").replace("'", "\\'") + "'"


def alle_domains(regel: dict, vorlagen: dict[str, list[str]] | None = None) -> list[str]:
    """Domains aus den gewählten Vorlagen plus eigene Domains, ohne Duplikate."""
    ergebnis: list[str] = []
    for vid in regel.get("vorlagen", []):
        for d in (vorlagen or {}).get(vid, []):
            if d not in ergebnis:
                ergebnis.append(d)
    for d in regel.get("domains", []):
        if d not in ergebnis:
            ergebnis.append(d)
    return ergebnis


def adguard_regeln(regel: dict, vorlagen: dict[str, list[str]] | None = None) -> list[str]:
    """Erzeugt die AdGuard-Filterregeln für eine Sperrstunde-Regel."""
    clients = [c for c in regel.get("clients", []) if c.strip()]
    zusatz = "$client=" + "|".join(_client_wert(c) for c in clients) if clients else ""
    return [f"||{d}^{zusatz}" for d in alle_domains(regel, vorlagen)]


def soll_block(regeln: list[dict], jetzt: datetime,
               vorlagen: dict[str, list[str]] | None = None) -> list[str]:
    """Alle Filterregeln, die zum Zeitpunkt `jetzt` aktiv sein sollen (ohne Duplikate)."""
    ergebnis: list[str] = []
    for r in regeln:
        if regel_aktiv(r, jetzt):
            for z in adguard_regeln(r, vorlagen):
                if z not in ergebnis:
                    ergebnis.append(z)
    return ergebnis


def block_lesen(user_rules: list[str]) -> list[str]:
    """Liest die aktuell von Sperrstunde verwalteten Regeln aus den AdGuard-Benutzerregeln."""
    drin, block = False, []
    for z in user_rules:
        if z == BLOCK_ANFANG:
            drin = True
        elif z == BLOCK_ENDE:
            drin = False
        elif drin:
            block.append(z)
    return block


def block_einsetzen(user_rules: list[str], block: list[str]) -> list[str]:
    """Ersetzt den Sperrstunde-Block in den Benutzerregeln; alles andere bleibt, wie es ist."""
    rest, drin = [], False
    for z in user_rules:
        if z == BLOCK_ANFANG:
            drin = True
        elif z == BLOCK_ENDE:
            drin = False
        elif not drin:
            rest.append(z)
    while rest and not rest[-1].strip():
        rest.pop()
    if block:
        rest += [BLOCK_ANFANG, *block, BLOCK_ENDE]
    return rest
