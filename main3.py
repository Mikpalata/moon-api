"""API kolonistów Księżyca – projekt warsztatowy (FastAPI + SQLite)."""
import json
import os
import sqlite3
from collections import Counter
from enum import Enum

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

API_KEY = os.environ.get("API_KEY", "test-warsztat")
DB_PATH = os.environ.get("DB_PATH", "kolonisci.db")

app = FastAPI(title="Kolonia Księżycowa API")


class Role(str, Enum):
    elektryk = "elektryk"
    mechanik = "mechanik"
    rolnik = "rolnik"
    pracownik_fizyczny = "pracownik fizyczny"


class Gender(str, Enum):
    kobieta = "kobieta"
    mezczyzna = "mężczyzna"
    inna = "inna"
    nie_podano = "nie podano"


ROLE_LABELS = {
    Role.elektryk: "elektrycy",
    Role.mechanik: "mechanicy",
    Role.rolnik: "rolnicy",
    Role.pracownik_fizyczny: "pracownicy fizyczni",
}

SEED = [
    ("Anna Nowak", Gender.kobieta, Role.elektryk, ["instalacje elektryczne", "panele słoneczne", "lutowanie"]),
    ("Tomasz Lewandowski", Gender.mezczyzna, Role.elektryk, ["sieci zasilania", "akumulatory", "automatyka"]),
    ("Piotr Zieliński", Gender.mezczyzna, Role.mechanik, ["naprawa łazików", "spawanie", "hydraulika"]),
    ("Ewa Mazur", Gender.kobieta, Role.mechanik, ["druk 3D", "silniki", "systemy podtrzymania życia"]),
    ("Marta Wójcik", Gender.kobieta, Role.rolnik, ["hydroponika", "uprawa roślin", "kompostowanie"]),
    ("Jan Krawczyk", Gender.mezczyzna, Role.rolnik, ["szklarnie", "nawadnianie", "hodowla grzybów"]),
    ("Kasia Kamińska", Gender.kobieta, Role.pracownik_fizyczny, ["budowa habitatów", "transport", "górnictwo"]),
    ("Marek Dąbrowski", Gender.mezczyzna, Role.pracownik_fizyczny, ["kopanie regolitu", "obsługa maszyn", "magazynowanie"]),
]


class ColonistIn(BaseModel):
    name: str = Field(..., min_length=2, max_length=80)
    gender: Gender = Gender.nie_podano
    role: Role
    skills: list[str] = Field(..., min_length=1, max_length=10)


def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def to_dict(row):
    return {"id": row["id"], "name": row["name"], "gender": row["gender"], "role": row["role"],
            "skills": json.loads(row["skills"])}


def check_key(key):
    if key != API_KEY:
        raise HTTPException(401, "Brak autoryzacji – podaj nagłówek x-api-key")


@app.on_event("startup")
def init_db():
    with db() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS colonists (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL, role TEXT NOT NULL, skills TEXT NOT NULL,
            gender TEXT NOT NULL DEFAULT 'nie podano')""")
        cols = [r["name"] for r in conn.execute("PRAGMA table_info(colonists)")]
        if "gender" not in cols:  # starsza baza bez kolumny płci
            conn.execute("ALTER TABLE colonists ADD COLUMN gender TEXT NOT NULL DEFAULT 'nie podano'")
        if conn.execute("SELECT COUNT(*) FROM colonists").fetchone()[0] == 0:
            conn.executemany(
                "INSERT INTO colonists (name, gender, role, skills) VALUES (?, ?, ?, ?)",
                [(n, g.value, r.value, json.dumps(s, ensure_ascii=False)) for n, g, r, s in SEED])


@app.get("/roles")
def list_roles():
    """Klasy kolonistów, liczba osób w każdej z nich i podział według płci."""
    with db() as conn:
        rows = list(conn.execute("SELECT role, gender FROM colonists"))
    result = []
    for r in Role:
        genders = Counter(x["gender"] for x in rows if x["role"] == r.value)
        result.append({"role": r.value, "label": ROLE_LABELS[r],
                       "count": sum(genders.values()), "by_gender": dict(genders)})
    return {"roles": result}


@app.get("/genders")
def genders_summary():
    """Ile osób każdej płci jest w kolonii."""
    with db() as conn:
        counts = Counter(r["gender"] for r in conn.execute("SELECT gender FROM colonists"))
    return {"genders": {g.value: counts.get(g.value, 0) for g in Gender}}


@app.get("/colonists")
def list_colonists(role: Role | None = None, gender: Gender | None = None,
                   skill: str | None = None):
    """Lista zapisanych. Filtry: ?role=rolnik, ?gender=kobieta, ?skill=spawanie"""
    with db() as conn:
        rows = [to_dict(r) for r in conn.execute("SELECT * FROM colonists")]
    if role:
        rows = [c for c in rows if c["role"] == role.value]
    if gender:
        rows = [c for c in rows if c["gender"] == gender.value]
    if skill:
        rows = [c for c in rows if skill.lower() in (s.lower() for s in c["skills"])]
    return {"count": len(rows), "colonists": rows}


@app.get("/colonists/{colonist_id}")
def get_colonist(colonist_id: int):
    with db() as conn:
        row = conn.execute("SELECT * FROM colonists WHERE id = ?", (colonist_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Nie ma takiego kolonisty")
    return to_dict(row)


@app.post("/colonists", status_code=201)
def add_colonist(c: ColonistIn, x_api_key: str = Header(None)):
    check_key(x_api_key)
    skills = [s.strip().lower() for s in c.skills if s.strip()]
    with db() as conn:
        cur = conn.execute("INSERT INTO colonists (name, gender, role, skills) VALUES (?, ?, ?, ?)",
                           (c.name.strip(), c.gender.value, c.role.value,
                            json.dumps(skills, ensure_ascii=False)))
        new_id = cur.lastrowid
    return get_colonist(new_id)


@app.delete("/colonists/{colonist_id}")
def delete_colonist(colonist_id: int, x_api_key: str = Header(None)):
    check_key(x_api_key)
    with db() as conn:
        deleted = conn.execute("DELETE FROM colonists WHERE id = ?", (colonist_id,)).rowcount
    if not deleted:
        raise HTTPException(404, "Nie ma takiego kolonisty")
    return {"deleted": colonist_id}


@app.get("/skills")
def skills_summary():
    """Ile osób ma każdą umiejętność – czy kolonia ma wszystkie kompetencje?"""
    with db() as conn:
        rows = [to_dict(r) for r in conn.execute("SELECT * FROM colonists")]
    counts = Counter(s for c in rows for s in c["skills"])
    return {"total_colonists": len(rows), "skills": dict(counts.most_common())}


@app.get("/health")
def health():
    return {"status": "ok"}
