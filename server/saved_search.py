"""Transactional search projection for active saves only."""

from fastapi import HTTPException
from pydantic import BaseModel


def rebuild(db):
    db.execute("DELETE FROM saved_fts")
    db.execute("INSERT INTO saved_fts(rowid,content) SELECT id,content FROM saved_text")


def install(db):
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='saved_fts'").fetchone():
        return
    db.execute("CREATE VIRTUAL TABLE saved_fts USING fts5(content, tokenize='trigram')")
    db.execute("""CREATE VIEW saved_text AS SELECT p.id,
        coalesce(p.title,'') || char(10) || coalesce(p.body,'') || char(10) ||
        coalesce(p.source,'') || char(10) || coalesce(p.topic,'') || char(10) ||
        coalesce(p.excerpt,'') || char(10) || s.note || char(10) || s.tags || char(10) ||
        coalesce((SELECT group_concat(json_extract(value,'$.text'),char(10))
            FROM json_each(CASE WHEN json_valid(p.blocks) THEN p.blocks ELSE '[]' END)
            WHERE type='object'),'') || char(10) ||
        coalesce((SELECT result_text FROM ai_results WHERE post_id=p.id AND status='ready'
            AND task_type='title_translate' ORDER BY id DESC LIMIT 1),'') content
        FROM posts p JOIN saves s ON s.post_id=p.id""")
    for table, key in (
        ("posts", "id"),
        ("saves", "post_id"),
        ("ai_results", "post_id"),
    ):
        for op in ("INSERT", "DELETE", "UPDATE"):
            ref = ("OLD" if op == "DELETE" else "NEW") + "." + key
            db.execute(f"""CREATE TRIGGER saved_text_{table}_{op} AFTER {op} ON {table}
                BEGIN
                  DELETE FROM saved_fts WHERE rowid={ref};
                  INSERT INTO saved_fts(rowid,content) SELECT id,content FROM saved_text WHERE id={ref};
                END""")
    rebuild(db)


class Filters(BaseModel):
    q: str = ""
    folder_id: int | None = None
    source: str = ""
    tag: str = ""
    since: int = 0
    until: int = 2**62
    order: str = "newest"
    limit: int = -1
    offset: int = 0
    status: str = ""

    def find(self, db, columns):
        if (
            self.order not in ("newest", "oldest")
            or self.limit < -1
            or self.limit == 0
            or self.offset < 0
        ):
            raise HTTPException(400, "排序或分页参数无效")
        direction = "DESC" if self.order == "newest" else "ASC"
        clauses = ["s.saved_at BETWEEN ? AND ?"]
        values = [self.since, self.until]
        if self.folder_id is not None:
            clauses.append("s.folder_id=?")
            values.append(self.folder_id)
        if self.source:
            clauses.append("p.source=?")
            values.append(self.source)
        if self.tag:
            clauses.append("EXISTS(SELECT 1 FROM json_each(s.tags) WHERE value=?)")
            values.append(self.tag)
        if self.status:
            clauses.append("p.id IN (SELECT post_id FROM archives WHERE status=?)")
            values.append(self.status)
        term = self.q.strip()
        if term:
            if len(term) >= 3:
                clauses.append(
                    "p.id IN (SELECT rowid FROM saved_fts WHERE saved_fts MATCH ?)"
                )
                values.append('"' + term.replace('"', '""') + '"')
            else:
                clauses.append(
                    "p.id IN (SELECT rowid FROM saved_fts WHERE instr(lower(content),lower(?)))"
                )
                values.append(term)
        return db.execute(
            f"""SELECT {columns} FROM saves s JOIN posts p ON p.id=s.post_id
            WHERE {" AND ".join(clauses)} ORDER BY s.saved_at {direction},p.id {direction}
            LIMIT ? OFFSET ?""",
            (*values, self.limit, self.offset),
        ).fetchall()
