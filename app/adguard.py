"""Schlanker Client für die AdGuard-Home-API."""

from __future__ import annotations

import httpx


class AdGuard:
    def __init__(self, url: str, user: str, password: str):
        self.url = url.rstrip("/")
        auth = (user, password) if user else None
        self._http = httpx.AsyncClient(base_url=self.url, auth=auth, timeout=10)

    async def _get(self, pfad: str) -> dict:
        r = await self._http.get(pfad)
        r.raise_for_status()
        return r.json() if r.content else {}

    async def status(self) -> dict:
        return await self._get("/control/status")

    async def benutzerregeln(self) -> list[str]:
        d = await self._get("/control/filtering/status")
        return d.get("user_rules") or []

    async def benutzerregeln_setzen(self, regeln: list[str]) -> None:
        r = await self._http.post("/control/filtering/set_rules", json={"rules": regeln})
        r.raise_for_status()

    async def clients(self) -> list[dict]:
        """Persistente Clients (Name + Kennungen) und automatisch erkannte Geräte."""
        d = await self._get("/control/clients")
        ergebnis = []
        for c in d.get("clients") or []:
            name = c.get("name", "")
            # persistente Clients werden in $client über ihren Namen angesprochen
            ergebnis.append({"name": name, "wert": name, "ids": c.get("ids") or [], "art": "persistent"})
        bekannt = {i for c in ergebnis for i in c["ids"]}
        for c in d.get("auto_clients") or []:
            ip = c.get("ip", "")
            if ip and ip not in bekannt:
                # automatisch erkannte Geräte sicherheitshalber über die IP
                ergebnis.append({"name": c.get("name") or ip, "wert": ip, "ids": [ip], "art": "auto"})
        return ergebnis

    async def schliessen(self) -> None:
        await self._http.aclose()
