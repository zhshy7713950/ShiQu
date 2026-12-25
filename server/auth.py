import hashlib
import secrets
from time import time

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, SecretStr

from .storage import database


class Credentials(BaseModel):
    name: str = Field(max_length=64)
    password: SecretStr = Field(max_length=256)
    device: str = Field(min_length=1, max_length=64)


def derive(password, salt):
    return hashlib.scrypt(
        password.encode(), salt=salt, n=32768, r=8, p=3, maxmem=67108864
    )


def initialize(directory, name, password, reset=False):
    if not (1 <= len(name.strip()) <= 64 and 12 <= len(password) <= 256):
        raise ValueError("请输入账号和 12～256 位密码")
    salt = secrets.token_bytes(16)
    with database(directory) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS account (
            id INTEGER PRIMARY KEY CHECK(id=1), name TEXT, salt BLOB, verifier BLOB)""")
        db.execute("""CREATE TABLE IF NOT EXISTS sessions (
            id INTEGER PRIMARY KEY AUTOINCREMENT, digest BLOB UNIQUE,
            device TEXT, created INTEGER, expires INTEGER)""")
        db.execute("BEGIN IMMEDIATE")
        if not reset and db.execute("SELECT 1 FROM account").fetchone():
            raise ValueError("账号已存在")
        db.execute("DELETE FROM sessions")
        db.execute(
            "INSERT OR REPLACE INTO account VALUES(1,?,?,?)",
            (name.strip(), salt, derive(password, salt)),
        )


def fingerprint(token):
    return hashlib.sha256(token.encode()).digest()


def protected_routes(app, directory, now=time):
    with database(directory) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS account (
            id INTEGER PRIMARY KEY CHECK(id=1), name TEXT,salt BLOB, verifier BLOB)""")
        db.execute("""CREATE TABLE IF NOT EXISTS sessions (
            id INTEGER PRIMARY KEY AUTOINCREMENT, digest BLOB UNIQUE,
            device TEXT, created INTEGER, expires INTEGER)""")

    def require_session(request: Request):
        header = request.headers.get("authorization", "")
        if header.startswith("Bearer "):
            with database(directory) as db:
                row = db.execute(
                    "SELECT id FROM sessions WHERE digest=? AND expires>?",
                    (fingerprint(header[7:]), now()),
                ).fetchone()
                if row:
                    return row["id"]
        raise HTTPException(401, "请重新登录")

    routes = APIRouter(dependencies=[Depends(require_session)])

    @routes.get("/v1/sessions")
    def sessions(current: int = Depends(require_session)):
        with database(directory) as db:
            return [
                dict(row, current=row["id"] == current)
                for row in db.execute(
                    "SELECT id,device,created FROM sessions WHERE expires>? ORDER BY id DESC",
                    (now(),),
                )
            ]

    @app.post("/v1/login")
    def login(credentials: Credentials):
        with database(directory) as db:
            db.execute("BEGIN IMMEDIATE")
            user = db.execute("SELECT * FROM account").fetchone()
            if (
                not user
                or not secrets.compare_digest(
                    user["verifier"],
                    derive(credentials.password.get_secret_value(), user["salt"]),
                )
                or user["name"] != credentials.name
            ):
                raise HTTPException(401, "账号或密码错误")
            token = secrets.token_urlsafe(32)
            created = int(now())
            db.execute("DELETE FROM sessions WHERE expires<=?", (created,))
            db.execute(
                "INSERT INTO sessions(digest,device,created,expires) VALUES(?,?,?,?)",
                (fingerprint(token), credentials.device, created, created + 30 * 86400),
            )
            return {"token": token}

    @routes.delete("/v1/sessions/{identifier}")
    def revoke(identifier: str, current: int = Depends(require_session)):
        with database(directory) as db:
            db.execute(
                "DELETE FROM sessions WHERE id=?",
                (current if identifier == "current" else identifier,),
            )
        return {"ok": True}

    return routes
