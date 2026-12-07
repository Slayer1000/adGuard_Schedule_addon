from datetime import datetime, timedelta

from app import zeitplan as zp

# 2026-12-07 ist ein Montag
MO = datetime(2026, 12, 7)


def bei(tag: int, hh: int, mm: int = 0) -> datetime:
    return MO + timedelta(days=tag, hours=hh, minutes=mm)


ABENDS = {"tage": [0, 1, 2, 3, 4], "von": "18:00", "bis": "06:00"}  # Mo–Fr abends bis morgens


def test_ueber_mitternacht():
    assert not zp.fenster_aktiv(ABENDS, bei(0, 17, 59))
    assert zp.fenster_aktiv(ABENDS, bei(0, 18, 0))
    assert zp.fenster_aktiv(ABENDS, bei(1, 5, 59))   # Di früh, gehört zu Mo abends
    assert not zp.fenster_aktiv(ABENDS, bei(1, 6, 0))
    assert zp.fenster_aktiv(ABENDS, bei(5, 3, 0))    # Sa früh, gehört zu Fr abends
    assert not zp.fenster_aktiv(ABENDS, bei(5, 20, 0))  # Sa abends nicht gewählt
    assert not zp.fenster_aktiv(ABENDS, bei(0, 3, 0))   # Mo früh: So war nicht gewählt


def test_innerhalb_eines_tages():
    f = {"tage": [6], "von": "09:00", "bis": "12:30"}
    assert zp.fenster_aktiv(f, bei(6, 9, 0))
    assert zp.fenster_aktiv(f, bei(6, 12, 29))
    assert not zp.fenster_aktiv(f, bei(6, 12, 30))
    assert not zp.fenster_aktiv(f, bei(5, 10, 0))


def test_ganzer_tag():
    f = {"tage": [2], "von": "00:00", "bis": "00:00"}
    assert zp.fenster_aktiv(f, bei(2, 0, 0))
    assert zp.fenster_aktiv(f, bei(2, 23, 59))
    assert not zp.fenster_aktiv(f, bei(3, 0, 0))


def test_regel_aus_und_pause():
    r = {"aktiv": True, "zeitfenster": [ABENDS], "domains": ["a.de"]}
    assert zp.regel_aktiv(r, bei(0, 20))
    assert not zp.regel_aktiv({**r, "aktiv": False}, bei(0, 20))
    pause = {**r, "pausiert_bis": bei(0, 20, 30).isoformat()}
    assert not zp.regel_aktiv(pause, bei(0, 20, 10))
    assert zp.regel_aktiv(pause, bei(0, 20, 30))


def test_adguard_regeln():
    r = {"domains": ["kleinanzeigen.de"], "clients": ["SK_iphone"]}
    assert zp.adguard_regeln(r) == ["||kleinanzeigen.de^$client='SK_iphone'"]
    r = {"domains": ["a.de", "b.de"], "clients": ["Lui iphone", "192.168.21.31", "O'Neil"]}
    assert zp.adguard_regeln(r) == [
        "||a.de^$client='Lui iphone'|192.168.21.31|'O\\'Neil'",
        "||b.de^$client='Lui iphone'|192.168.21.31|'O\\'Neil'",
    ]
    assert zp.adguard_regeln({"domains": ["a.de"], "clients": []}) == ["||a.de^"]


def test_domain_aufraeumen():
    assert zp.domain_normalisieren("https://www.Kleinanzeigen.de/s-anzeige/123") == "kleinanzeigen.de"
    assert zp.domain_normalisieren("||reddit.com^") == "reddit.com"
    assert zp.domain_normalisieren("*.tiktok.com") == "tiktok.com"
    assert zp.domain_gueltig("api.kleinanzeigen.de")
    assert not zp.domain_gueltig("kein domain")
    assert not zp.domain_gueltig("localhost")


def test_block_ersetzen_laesst_eigene_regeln_in_ruhe():
    eigene = ["||werbung.de^", "@@||ausnahme.de^"]
    mit = zp.block_einsetzen(eigene, ["||x.de^"])
    assert mit == eigene + [zp.BLOCK_ANFANG, "||x.de^", zp.BLOCK_ENDE]
    assert zp.block_lesen(mit) == ["||x.de^"]
    neu = zp.block_einsetzen(mit, ["||y.de^", "||z.de^"])
    assert neu == eigene + [zp.BLOCK_ANFANG, "||y.de^", "||z.de^", zp.BLOCK_ENDE]
    assert zp.block_einsetzen(neu, []) == eigene


def test_soll_block_ohne_doppelte():
    r1 = {"aktiv": True, "zeitfenster": [ABENDS], "domains": ["a.de"], "clients": []}
    r2 = {"aktiv": True, "zeitfenster": [ABENDS], "domains": ["a.de", "b.de"], "clients": []}
    assert zp.soll_block([r1, r2], bei(0, 20)) == ["||a.de^", "||b.de^"]
    assert zp.soll_block([r1, r2], bei(0, 12)) == []


def test_vorlagen_und_eigene_domains():
    vorlagen = {"tiktok": ["tiktok.com", "tiktokv.eu"], "reddit": ["reddit.com"]}
    r = {"vorlagen": ["tiktok", "reddit"], "domains": ["reddit.com", "extra.de"], "clients": ["SK_iphone"]}
    assert zp.alle_domains(r, vorlagen) == ["tiktok.com", "tiktokv.eu", "reddit.com", "extra.de"]
    assert zp.adguard_regeln(r, vorlagen)[1] == "||tiktokv.eu^$client='SK_iphone'"
    # alte Regeln ohne Vorlagen funktionieren weiter
    assert zp.alle_domains({"domains": ["a.de"]}, vorlagen) == ["a.de"]


def test_vorlagen_datei_gueltig():
    import json
    from pathlib import Path
    daten = json.loads((Path(__file__).parent.parent / "app" / "vorlagen.json").read_text())
    ids = [v["id"] for v in daten]
    assert len(ids) == len(set(ids))
    for v in daten:
        assert v["name"] and v["gruppe"] and v["domains"]
        for d in v["domains"]:
            assert zp.domain_gueltig(d), d
            assert zp.domain_normalisieren(d) == d, d
