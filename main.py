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


ROLE_LABELS = {
    Role.elektryk: "elektrycy",
    Role.mechanik: "mechanicy",
    Role.rolnik: "rolnicy",
    Role.pracownik_fizyczny: "pracownicy fizyczni",
}

SEED = [
    ("Anna Nowak", Role.elektryk, ["instalacje elektryczne", "panele słoneczne", "lutowanie"]),
    ("Tomasz Lewandowski", Role.elektryk, ["sieci zasilania", "akumulatory", "automatyka"]),
    ("Piotr Zieliński", Role.mechanik, ["naprawa łazików", "spawanie", "hydraulika"]),
    ("Ewa Mazur", Role.mechanik, ["druk 3D", "silniki", "systemy podtrzymania życia"]),
    ("Marta Wójcik", Role.rolnik, ["hydroponika", "uprawa roślin", "kompostowanie"]),
    ("Jan Krawczyk", Role.rolnik, ["szklarnie", "nawadnianie", "hodowla grzybów"]),
    ("Kasia Kamińska", Role.pracownik_fizyczny, ["budowa habitatów", "transport", "górnictwo"]),
    ("Marek Dąbrowski", Role.pracownik_fizyczny, ["kopanie regolitu", "obsługa maszyn", "magazynowanie"]),
]


class ColonistIn(BaseModel):
    name: str = Field(..., min_length=2, max_length=80)
    role: Role
    skills: list[str] = Field(..., min_length=1, max_length=10)


def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def to_dict(row):
    return {"id": row["id"], "name": row["name"], "role": row["role"],
            "skills": json.loads(row["skills"])}


def check_key(key):
    if key != API_KEY:
        raise HTTPException(401, "Brak autoryzacji – podaj nagłówek x-api-key")


@app.on_event("startup")
def init_db():
    with db() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS colonists (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL, role TEXT NOT NULL, skills TEXT NOT NULL)""")
        if conn.execute("SELECT COUNT(*) FROM colonists").fetchone()[0] == 0:
            conn.executemany(
                "INSERT INTO colonists (name, role, skills) VALUES (?, ?, ?)",
                [(n, r.value, json.dumps(s, ensure_ascii=False)) for n, r, s in SEED])


@app.get("/roles")
def list_roles():
    """Klasy kolonistów i liczba osób w każdej z nich."""
    with db() as conn:
        counts = Counter(r["role"] for r in conn.execute("SELECT role FROM colonists"))
    return {"roles": [{"role": r.value, "label": ROLE_LABELS[r], "count": counts.get(r.value, 0)}
                      for r in Role]}


@app.get("/colonists")
def list_colonists(role: Role | None = None, skill: str | None = None):
    """Lista zapisanych. Filtry: ?role=rolnik lub ?skill=spawanie"""
    with db() as conn:
        rows = [to_dict(r) for r in conn.execute("SELECT * FROM colonists")]
    if role:
        rows = [c for c in rows if c["role"] == role.value]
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
        cur = conn.execute("INSERT INTO colonists (name, role, skills) VALUES (?, ?, ?)",
                           (c.name.strip(), c.role.value,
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
