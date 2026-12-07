"""Minimaler AdGuard-Home-Nachbau zum lokalen Testen:  uvicorn tests.mock_adguard:app --port 3999"""

from fastapi import Depends, FastAPI, HTTPException
from fastapi.security import HTTPBasic, HTTPBasicCredentials

app = FastAPI()
sicherheit = HTTPBasic()
REGELN = ["||eigene-regel.de^"]


def pruefen(c: HTTPBasicCredentials = Depends(sicherheit)):
    if (c.username, c.password) != ("admin", "geheim"):
        raise HTTPException(401)


@app.get("/control/status", dependencies=[Depends(pruefen)])
def status():
    return {"running": True, "version": "mock"}


@app.get("/control/filtering/status", dependencies=[Depends(pruefen)])
def filtering():
    return {"enabled": True, "user_rules": REGELN}


@app.post("/control/filtering/set_rules", dependencies=[Depends(pruefen)])
def set_rules(daten: dict):
    REGELN[:] = daten["rules"]
    return ""


@app.get("/control/clients", dependencies=[Depends(pruefen)])
def clients():
    return {
        "clients": [
            {"name": "SK_iphone", "ids": ["192.168.21.149"]},
            {"name": "Lui iphone", "ids": ["192.168.21.31"]},
            {"name": "Frieda_iphone", "ids": ["192.168.21.155"]},
        ],
        "auto_clients": [{"ip": "192.168.21.22", "name": "nobara.fritz.box"},
                         {"ip": "192.168.21.149", "name": "iphone.fritz.box"}],
    }
