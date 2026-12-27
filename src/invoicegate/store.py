"""SQLite storage of the study. Answers are kept raw, so the report can be redone without the model."""

import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS readings (
  setup TEXT NOT NULL,          -- extract.setup_id(): prompt, schema and image size
  model TEXT NOT NULL,
  note TEXT NOT NULL,
  format TEXT NOT NULL,
  file_sha256 TEXT NOT NULL,
  started_at REAL NOT NULL,
  seconds REAL NOT NULL,
  input_tokens INTEGER,
  output_tokens INTEGER,
  raw TEXT NOT NULL,            -- the provider's answer, never the picture sent
  text_layer TEXT,              -- the second reading, NULL when there is none
  barcode TEXT,
  weights TEXT,                 -- Ollama's digest: a model name can point to other weights later
  PRIMARY KEY (setup, model, note, format)
);
"""


def connect(path) -> sqlite3.Connection:
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMA)
    return db


def save(db, **row) -> None:
    columns, marks = ", ".join(row), ", ".join("?" * len(row))
    with db:
        db.execute(f"INSERT INTO readings ({columns}) VALUES ({marks})", (*row.values(),))


def load(db, setup, model) -> list[sqlite3.Row]:
    return db.execute("SELECT * FROM readings WHERE setup = ? AND model = ?", (setup, model)).fetchall()


def latest(db) -> tuple[str, str] | None:
    row = db.execute("SELECT setup, model FROM readings ORDER BY started_at DESC LIMIT 1").fetchone()
    return tuple(row) if row else None
