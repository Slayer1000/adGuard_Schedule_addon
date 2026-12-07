"""Sperrstunde – zeitgesteuerte Sperrregeln für AdGuard Home."""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import os
import secrets
import uuid
from collections import deque
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator, model_validator

from . import zeitplan as zp
from .adguard import AdGuard

# ------------------------------------------------------------------ Einstellungen
ADGUARD_URL = os.environ.get("ADGUARD_URL", "http://192.168.21.105:8080")
ADGUARD_USER = os.environ.get("ADGUARD_USER", "")
ADGUARD_PASSWORD = os.environ.get("ADGUARD_PASSWORD", "")
UI_USER = os.environ.get("UI_USER", "")
UI_PASSWORD = os.environ.get("UI_PASSWORD", "")
INTERVALL = int(os.environ.get("SYNC_INTERVALL", "30"))
DATEN = Path(os.environ.get("DATEN_VERZEICHNIS", "/data"))
REGEL_DATEI = DATEN / "regeln.json"
STATIC = Path(__file__).parent / "static"
VORLAGEN = json.loads((Path(__file__).parent / "vorlagen.json").read_text())
VORLAGEN_DOMAINS = {v["id"]: v["domains"] for v in VORLAGEN}

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("sperrstunde")


# ------------------------------------------------------------------ Datenmodell
class Zeitfenster(BaseModel):
    tage: list[int] = Field(default_factory=list)
    von: str
    bis: str

    @field_validator("tage")
    @classmethod
    def _tage(cls, v):
        if not v or any(t not in range(7) for t in v):
            raise ValueError("mindestens ein Wochentag (0–6) nötig")
        return sorted(set(v))

    @field_validator("von", "bis")
    @classmethod
    def _zeit(cls, v):
        if not zp.zeit_gueltig(v):
            raise ValueError(f"ungültige Uhrzeit: {v}")
        return v


class RegelEingabe(BaseModel):
    name: str
    vorlagen: list[str] = Field(default_factory=list)
    domains: list[str] = Field(default_factory=list)
    clients: list[str] = Field(default_factory=list)
    zeitfenster: list[Zeitfenster]
    aktiv: bool = True

    @field_validator("name")
    @classmethod
    def _name(cls, v):
        v = v.strip()
        if not v:
            raise ValueError("Name fehlt")
        return v[:80]

    @field_validator("domains")
    @classmethod
    def _domains(cls, v):
        ergebnis = []
        for d in v:
            n = zp.domain_normalisieren(d)
            if not n:
                continue
            if not zp.domain_gueltig(n):
                raise ValueError(f"ungültige Domain: {d}")
            if n not in ergebnis:
                ergebnis.append(n)
        return ergebnis

    @field_validator("vorlagen")
    @classmethod
    def _vorlagen(cls, v):
        unbekannt = [x for x in v if x not in VORLAGEN_DOMAINS]
        if unbekannt:
            raise ValueError(f"unbekannte Vorlage: {', '.join(unbekannt)}")
        return list(dict.fromkeys(v))

    @model_validator(mode="after")
    def _etwas_sperren(self):
        if not self.vorlagen and not self.domains:
            raise ValueError("mindestens einen Dienst oder eine Domain auswählen")
        return self

    @field_validator("zeitfenster")
    @classmethod
    def _fenster(cls, v):
        if not v:
            raise ValueError("mindestens ein Zeitfenster nötig")
        return v


class PauseEingabe(BaseModel):
    minuten: int = Field(ge=0, le=24 * 60)


# ------------------------------------------------------------------ Speicher
class Speicher:
    def __init__(self, datei: Path):
        self.datei = datei
        self.regeln: list[dict] = []
        if datei.exists():
            self.regeln = json.loads(datei.read_text()).get("regeln", [])

    def speichern(self) -> None:
        self.datei.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.datei.with_suffix(".tmp")
        tmp.write_text(json.dumps({"regeln": self.regeln}, ensure_ascii=False, indent=2))
        tmp.replace(self.datei)

    def finden(self, rid: str) -> dict:
        for r in self.regeln:
            if r["id"] == rid:
                return r
        raise HTTPException(404, "Regel nicht gefunden")


# ------------------------------------------------------------------ Abgleich mit AdGuard
class Zustand:
    def __init__(self):
        self.adguard_ok = False
        self.fehler: str | None = None
        self.letzter_abgleich: str | None = None
        self.aktuell_gesetzt: list[str] = []
        self.protokoll: deque = deque(maxlen=100)
        self.sperre = asyncio.Lock()

    def melden(self, text: str) -> None:
        log.info(text)
        self.protokoll.appendleft({"zeit": datetime.now().isoformat(timespec="seconds"), "text": text})


speicher = Speicher(REGEL_DATEI)
zustand = Zustand()
adguard = AdGuard(ADGUARD_URL, ADGUARD_USER, ADGUARD_PASSWORD)


def pausen_aufraeumen(jetzt: datetime) -> None:
    geaendert = False
    for r in speicher.regeln:
        p = r.get("pausiert_bis")
        if p and jetzt >= datetime.fromisoformat(p):
            r["pausiert_bis"] = None
            geaendert = True
            zustand.melden(f"Pause für „{r['name']}“ ist vorbei")
    if geaendert:
        speicher.speichern()


async def abgleichen(grund: str = "") -> None:
    async with zustand.sperre:
        jetzt = datetime.now()
        pausen_aufraeumen(jetzt)
        soll = zp.soll_block(speicher.regeln, jetzt, VORLAGEN_DOMAINS)
        try:
            regeln = await adguard.benutzerregeln()
            ist = zp.block_lesen(regeln)
            if ist != soll:
                await adguard.benutzerregeln_setzen(zp.block_einsetzen(regeln, soll))
                vorher, nachher = set(ist), set(soll)
                for z in nachher - vorher:
                    zustand.melden(f"Sperre an: {z}")
                for z in vorher - nachher:
                    zustand.melden(f"Sperre aus: {z}")
                if grund:
                    zustand.melden(f"Abgleich ({grund}) – {len(soll)} Regel(n) aktiv")
            if not zustand.adguard_ok:
                zustand.melden("Verbindung zu AdGuard steht")
            zustand.adguard_ok, zustand.fehler = True, None
            zustand.aktuell_gesetzt = soll
        except Exception as e:  # Netzwerk, Anmeldung …
            meldung = f"{type(e).__name__}: {e}"
            if zustand.fehler != meldung:
                zustand.melden(f"AdGuard nicht erreichbar – {meldung}")
            zustand.adguard_ok, zustand.fehler = False, meldung
        zustand.letzter_abgleich = jetzt.isoformat(timespec="seconds")


async def schleife() -> None:
    while True:
        await abgleichen()
        # kurz nach jedem Minutenwechsel prüfen, damit 18:00 auch 18:00 ist
        jetzt = datetime.now()
        bis_minute = 60 - jetzt.second - jetzt.microsecond / 1e6 + 1
        await asyncio.sleep(min(INTERVALL, bis_minute))


@asynccontextmanager
async def lebenszyklus(app: FastAPI):
    zustand.melden(f"Sperrstunde gestartet – AdGuard: {ADGUARD_URL}")
    aufgabe = asyncio.create_task(schleife())
    yield
    aufgabe.cancel()
    await adguard.schliessen()


app = FastAPI(title="Sperrstunde", lifespan=lebenszyklus)


# ------------------------------------------------------------------ optionaler Passwortschutz
@app.middleware("http")
async def anmeldung(request: Request, call_next):
    if UI_PASSWORD and request.url.path != "/api/gesund":
        kopf = request.headers.get("authorization", "")
        ok = False
        if kopf.startswith("Basic "):
            try:
                u, _, p = base64.b64decode(kopf[6:]).decode().partition(":")
                ok = secrets.compare_digest(u, UI_USER or u) and secrets.compare_digest(p, UI_PASSWORD)
            except Exception:
                ok = False
        if not ok:
            return Response(status_code=401, headers={"WWW-Authenticate": 'Basic realm="Sperrstunde"'})
    return await call_next(request)


# ------------------------------------------------------------------ API
def mit_status(r: dict, jetzt: datetime) -> dict:
    return {**r, "vorlagen": r.get("vorlagen", []), "sperrt_gerade": zp.regel_aktiv(r, jetzt),
            "adguard_regeln": zp.adguard_regeln(r, VORLAGEN_DOMAINS)}


@app.get("/api/gesund")
async def gesund():
    return {"ok": True}


@app.get("/api/status")
async def status():
    return {
        "adguard_url": ADGUARD_URL,
        "adguard_ok": zustand.adguard_ok,
        "fehler": zustand.fehler,
        "letzter_abgleich": zustand.letzter_abgleich,
        "aktive_regeln": zustand.aktuell_gesetzt,
        "jetzt": datetime.now().isoformat(timespec="seconds"),
    }


@app.get("/api/vorlagen")
async def vorlagen():
    return VORLAGEN


@app.get("/api/regeln")
async def regeln_liste():
    jetzt = datetime.now()
    return [mit_status(r, jetzt) for r in speicher.regeln]


@app.post("/api/regeln")
async def regel_neu(e: RegelEingabe):
    r = {"id": uuid.uuid4().hex[:10], **e.model_dump(), "pausiert_bis": None}
    speicher.regeln.append(r)
    speicher.speichern()
    zustand.melden(f"Regel „{r['name']}“ angelegt")
    await abgleichen()
    return mit_status(r, datetime.now())


@app.put("/api/regeln/{rid}")
async def regel_aendern(rid: str, e: RegelEingabe):
    r = speicher.finden(rid)
    r.update(e.model_dump())
    speicher.speichern()
    zustand.melden(f"Regel „{r['name']}“ geändert")
    await abgleichen()
    return mit_status(r, datetime.now())


@app.delete("/api/regeln/{rid}")
async def regel_loeschen(rid: str):
    r = speicher.finden(rid)
    speicher.regeln.remove(r)
    speicher.speichern()
    zustand.melden(f"Regel „{r['name']}“ gelöscht")
    await abgleichen()
    return {"ok": True}


@app.post("/api/regeln/{rid}/pause")
async def regel_pause(rid: str, e: PauseEingabe):
    r = speicher.finden(rid)
    if e.minuten:
        bis = datetime.now() + timedelta(minutes=e.minuten)
        r["pausiert_bis"] = bis.isoformat(timespec="seconds")
        zustand.melden(f"„{r['name']}“ für {e.minuten} Min. freigegeben (bis {bis:%H:%M})")
    else:
        r["pausiert_bis"] = None
        zustand.melden(f"Pause für „{r['name']}“ beendet")
    speicher.speichern()
    await abgleichen()
    return mit_status(r, datetime.now())


@app.get("/api/clients")
async def clients():
    try:
        return await adguard.clients()
    except Exception as e:
        raise HTTPException(502, f"AdGuard nicht erreichbar: {e}")


@app.post("/api/abgleich")
async def abgleich_jetzt():
    await abgleichen("von Hand")
    return await status()


@app.get("/api/protokoll")
async def protokoll():
    return list(zustand.protokoll)


@app.exception_handler(ValueError)
async def wertfehler(_, e: ValueError):
    return JSONResponse(status_code=422, content={"detail": str(e)})


# ------------------------------------------------------------------ Oberfläche
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/")
async def start():
    return FileResponse(STATIC / "index.html")
