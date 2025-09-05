# api_main.py — FastAPI + MySQL (SQLAlchemy + PyMySQL)
import os
from typing import List, Optional
from datetime import datetime, date

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, HttpUrl
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL

# ---------- env ----------
load_dotenv()
DB_TYPE = os.getenv("DB_TYPE", "mysql")
DB_HOST = os.getenv("DB_HOST", "localhost")
DB_PORT = int(os.getenv("DB_PORT", "3306"))
DB_NAME = os.getenv("DB_NAME", "BookmarkBlog")
DB_USER = os.getenv("DB_USER", "root")
DB_PASSWORD = os.getenv("DB_PASSWORD", "")

# optional: configurable frontend CORS origin
FRONTEND_ORIGIN = os.getenv("FRONTEND_ORIGIN")
allow_origins = [FRONTEND_ORIGIN] if FRONTEND_ORIGIN else [
    "http://localhost:8501",
    "http://127.0.0.1:8501",
    "http://localhost",
    "http://127.0.0.1",
]

if DB_TYPE != "mysql":
    raise RuntimeError("This API build is for MySQL. Set DB_TYPE=mysql in .env")

# Safe URL builder (handles special chars in password)
DB_URL = URL.create(
    "mysql+pymysql",
    username=DB_USER,
    password=DB_PASSWORD,
    host=DB_HOST,
    port=DB_PORT,
    database=DB_NAME,
)

engine = create_engine(DB_URL, pool_pre_ping=True, pool_recycle=1800)

app = FastAPI(title="Bookmark Blog API (MySQL)")

# Allow Streamlit (or your deployed frontend) via CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=allow_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Allow Streamlit (localhost:8501) and same-origin calls
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:8501",
        "http://127.0.0.1:8501",
        "http://localhost",
        "http://127.0.0.1",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---------- models ----------
class TagIn(BaseModel):
    name: str

class BookmarkCreate(BaseModel):
    title: str
    description: Optional[str] = None
    url: HttpUrl
    tags: List[str] = []

class BookmarkOut(BaseModel):
    Id: int
    Title: str
    Description: Optional[str] = None
    Url: str
    CreatedAt: str            # keep as string (we serialize to ISO below)
    Tags: Optional[str] = ""  # comma-joined list

# ---------- helpers ----------
def _row_to_dict_iso(row) -> dict:
    """Convert SQLAlchemy row to dict and ISO-serialize CreatedAt."""
    d = dict(row)
    v = d.get("CreatedAt")
    if isinstance(v, (datetime, date)):
        d["CreatedAt"] = v.isoformat()
    return d

# ---------- routes ----------
@app.get("/api/health")
def health():
    with engine.connect() as c:
        c.execute(text("SELECT 1"))
    return {"ok": True}

# ---- tags ----
@app.get("/api/tags")
def list_tags():
    with engine.connect() as c:
        rows = (
            c.execute(text("SELECT Id, Name FROM Tags ORDER BY Name"))
            .mappings()
            .all()
        )
    return [dict(r) for r in rows]

@app.post("/api/tags", status_code=201)
def create_tag(tag: TagIn):
    name = (tag.name or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="name required")
    with engine.begin() as c:
        # INSERT IGNORE avoids duplicate errors on MySQL
        c.execute(text("INSERT IGNORE INTO Tags (Name) VALUES (:n)"), {"n": name})
        row = (
            c.execute(text("SELECT Id, Name FROM Tags WHERE Name=:n"), {"n": name})
            .mappings()
            .first()
        )
    if not row:
        raise HTTPException(500, "failed to fetch tag")
    return dict(row)

# ---- bookmarks ----
@app.get("/api/bookmarks", response_model=List[BookmarkOut])
def list_bookmarks(
    search: str = Query(default=""),
    tag: str = Query(default="")
):
    params = {}
    where = "WHERE 1=1"

    # OR search across title OR description OR tag-name LIKE %q%
    if search:
        where += """
          AND (
               b.Title LIKE :q
            OR b.Description LIKE :q
            OR EXISTS (
                SELECT 1
                FROM BookmarkTags bt
                JOIN Tags t ON t.Id = bt.TagId
                WHERE bt.BookmarkId = b.Id
                  AND t.Name LIKE :q
            )
          )
        """
        params["q"] = f"%{search}%"

    # exact tag filter (optional)
    if tag:
        where += """
          AND EXISTS (
            SELECT 1 FROM BookmarkTags bt
            JOIN Tags t ON t.Id = bt.TagId
            WHERE bt.BookmarkId = b.Id AND t.Name = :tag
          )
        """
        params["tag"] = tag

    sql = f"""
      SELECT
        b.Id, b.Title, b.Description, b.Url, b.CreatedAt,
        COALESCE(GROUP_CONCAT(t.Name ORDER BY t.Name SEPARATOR ','), '') AS Tags
      FROM Bookmarks b
      LEFT JOIN BookmarkTags bt ON bt.BookmarkId = b.Id
      LEFT JOIN Tags t ON t.Id = bt.TagId
      {where}
      GROUP BY b.Id, b.Title, b.Description, b.Url, b.CreatedAt
      ORDER BY b.CreatedAt DESC
    """
    with engine.connect() as c:
        rows = c.execute(text(sql), params).mappings().all()
    return [_row_to_dict_iso(r) for r in rows]

@app.post("/api/bookmarks", response_model=BookmarkOut, status_code=201)
def create_bookmark(payload: BookmarkCreate):
    title = payload.title.strip()
    url = str(payload.url).strip()
    desc = (payload.description or "").strip() or None
    tags = [t.strip() for t in payload.tags if t.strip()]

    if not title or not url:
        raise HTTPException(400, "Title and URL are required")

    with engine.begin() as c:
        # insert bookmark
        c.execute(
            text("INSERT INTO Bookmarks (Title, Description, Url) VALUES (:t,:d,:u)"),
            {"t": title, "d": desc, "u": url},
        )
        bid = c.execute(text("SELECT LAST_INSERT_ID()")).scalar_one()

        # upsert tags + link table (INSERT IGNORE for MySQL)
        for name in tags:
            c.execute(text("INSERT IGNORE INTO Tags (Name) VALUES (:n)"), {"n": name})
            tid = c.execute(text("SELECT Id FROM Tags WHERE Name=:n"), {"n": name}).scalar_one()
            c.execute(
                text("INSERT IGNORE INTO BookmarkTags (BookmarkId, TagId) VALUES (:b, :t)"),
                {"b": bid, "t": tid},
            )

        # fetch row + aggregated tags
        row = (
            c.execute(
                text(
                    """
                    SELECT
                      b.Id, b.Title, b.Description, b.Url, b.CreatedAt,
                      COALESCE(GROUP_CONCAT(t.Name ORDER BY t.Name SEPARATOR ','), '') AS Tags
                    FROM Bookmarks b
                    LEFT JOIN BookmarkTags bt ON bt.BookmarkId = b.Id
                    LEFT JOIN Tags t ON t.Id = bt.TagId
                    WHERE b.Id = :id
                    GROUP BY b.Id, b.Title, b.Description, b.Url, b.CreatedAt
                    """
                ),
                {"id": bid},
            )
            .mappings()
            .first()
        )

    if not row:
        raise HTTPException(500, "failed to fetch bookmark after insert")
    return _row_to_dict_iso(row)

# local dev entrypoint
if __name__ == "__main__":
    import uvicorn
    port = int(os.getenv("API_PORT", "8000"))
    uvicorn.run("api_main:app", host="0.0.0.0", port=port, reload=True)
