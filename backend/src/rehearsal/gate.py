"""The front door of a deployed copy (docs/DEPLOY.md): accounts, logins, and one game server per account.

Accounts live in a SQLite database (REHEARSAL_DATA/users.db): a name and a salted scrypt hash of the password.
Logging in sets a signed cookie for 30 days. Each account gets its own folder (REHEARSAL_DATA/users/<name>) and its
own game server (rehearsal.server on a free local port), started on its first request, so one account's games,
scenarios, people and catalog never mix with another's. This server shows the built web app and forwards /api/...
to the logged-in account's game server.

Making an account needs the invite code REHEARSAL_INVITE, so a stranger who finds the address can't sign up.
Run: uvicorn rehearsal.gate:app --host 0.0.0.0 --port 8000
"""

import hashlib
import hmac
import html
import os
import re
import secrets
import socket
import sqlite3
import subprocess
import sys
import threading
import time
from pathlib import Path

import httpx
from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles

DATA = Path(os.environ.get("REHEARSAL_DATA", "/data"))
WEB = os.environ.get("REHEARSAL_WEB", "")
INVITE = os.environ.get("REHEARSAL_INVITE", "")
COOKIE = "rehearsal_login"
DAYS = 30
NAME = re.compile(r"^[a-z0-9_-]{2,24}$")  # also the account's folder name, so nothing that could leave DATA/users

app = FastAPI()
_lock = threading.Lock()


# --- accounts ---

def _db() -> sqlite3.Connection:
    DATA.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DATA / "users.db")
    db.execute("create table if not exists users (name text primary key, salt blob, hash blob, made real)")
    return db


def _hash(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)


def make_account(name: str, password: str) -> str:
    """'' if made, else why not."""
    if not NAME.match(name):
        return "Use 2 to 24 lower-case letters, digits, _ or -."
    if len(password) < 8:
        return "Use a password of at least 8 characters."
    salt = secrets.token_bytes(16)
    with _db() as db:
        try:
            db.execute("insert into users values (?, ?, ?, ?)", (name, salt, _hash(password, salt), time.time()))
        except sqlite3.IntegrityError:
            return "That name is taken."
    return ""


def check_password(name: str, password: str) -> bool:
    with _db() as db:
        row = db.execute("select salt, hash from users where name = ?", (name,)).fetchone()
    if not row:
        _hash(password, b"0" * 16)  # same time whether or not the name exists
        return False
    return hmac.compare_digest(_hash(password, row[0]), row[1])


# --- the login cookie: "<name>.<expires>.<signature>" ---

def _secret() -> bytes:
    p = DATA / "cookie_secret"
    with _lock:
        if not p.exists():
            DATA.mkdir(parents=True, exist_ok=True)
            p.write_bytes(secrets.token_bytes(32))
            p.chmod(0o600)
        return p.read_bytes()


def _sign(text: str) -> str:
    return hmac.new(_secret(), text.encode(), hashlib.sha256).hexdigest()


def make_cookie(name: str) -> str:
    body = f"{name}.{int(time.time()) + DAYS * 86400}"
    return f"{body}.{_sign(body)}"


def who(request: Request) -> str:
    """The logged-in account's name, or ''."""
    name, _, rest = request.cookies.get(COOKIE, "").partition(".")
    expires, _, sig = rest.partition(".")
    if not (name and expires.isdigit() and sig) or int(expires) < time.time():
        return ""
    return name if hmac.compare_digest(sig, _sign(f"{name}.{expires}")) else ""


# --- one game server per account ---

_games: dict[str, tuple[int, subprocess.Popen]] = {}


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def game_port(name: str) -> int:
    """The port of this account's game server, started if it isn't running."""
    with _lock:
        if name in _games and _games[name][1].poll() is None:
            return _games[name][0]
        home = DATA / "users" / name
        env = {**os.environ, "REHEARSAL_PORT": "", "REHEARSAL_WEB": ""}
        for var, folder in (("REHEARSAL_SESSIONS", "sessions"), ("REHEARSAL_MINE", "scenarios"),
                            ("REHEARSAL_CHARACTERS", "characters"), ("REHEARSAL_CATALOG_MINE", "catalog"),
                            ("REHEARSAL_GAPS", "gaps"), ("REHEARSAL_LEAKS", "leaks")):
            (home / folder).mkdir(parents=True, exist_ok=True)
            env[var] = str(home / folder)
        port = _free_port()
        env["REHEARSAL_PORT"] = str(port)  # the builder's tools call the game server back on this port
        proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "rehearsal.server:app", "--host", "127.0.0.1",
                                 "--port", str(port)], env=env)
        _games[name] = (port, proc)
    for _ in range(150):  # up to 30 s for it to start
        try:
            httpx.get(f"http://127.0.0.1:{port}/api/state", timeout=2, trust_env=False)  # local: never a proxy
            return port
        except httpx.TransportError:
            if proc.poll() is not None:
                raise RuntimeError(f"{name}'s game server stopped while starting")
            time.sleep(0.2)
    raise RuntimeError(f"{name}'s game server didn't start")


@app.get("/account")
def account(request: Request):
    """Who's logged in, for the pause menu's Log out button."""
    name = who(request)
    return {"name": name} if name else Response(status_code=401)


@app.api_route("/api/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
async def forward(path: str, request: Request):
    name = who(request)
    if not name:
        return Response(status_code=401)
    from fastapi.concurrency import run_in_threadpool
    port = await run_in_threadpool(game_port, name)
    # turns can take minutes. trust_env=False: the game is on this machine, so a system proxy (a VPN app) must
    # not see these calls; through one they came back 503
    async with httpx.AsyncClient(timeout=httpx.Timeout(600, connect=10), trust_env=False) as client:
        r = await client.request(request.method, f"http://127.0.0.1:{port}/api/{path}",
                                 params=request.query_params, content=await request.body(),
                                 headers={k: v for k, v in request.headers.items() if k.lower() in ("content-type", "accept")})
    keep = {k: v for k, v in r.headers.items() if k.lower() in ("content-type", "cache-control")}
    return Response(r.content, status_code=r.status_code, headers=keep)


# --- the login page ---

PAGE = """<!doctype html><html><head><meta charset="utf-8"><title>Rehearsal: log in</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>body{{font:16px system-ui,sans-serif;background:#1d1f24;color:#eee;display:grid;place-items:center;
min-height:100vh;margin:0}}form{{background:#2a2d34;padding:28px;border-radius:10px;width:300px;display:grid;gap:10px}}
input,button{{font:inherit;padding:9px;border-radius:6px;border:1px solid #555;background:#1d1f24;color:#eee}}
button{{background:#4a7bd0;border:0;cursor:pointer}}h1{{margin:0 0 6px;font-size:22px}}.err{{color:#f08080}}
a{{color:#9bb8f0}}small{{color:#aaa}}</style></head><body><form method="post" action="{action}">
<h1>Rehearsal</h1><small>{intro}</small>{error}
<input name="name" placeholder="name" autocomplete="username" required autofocus>
<input name="password" type="password" placeholder="password" autocomplete="{pw}" required>
{invite}<button>{button}</button><small>{other}</small></form></body></html>"""


def page(signup: bool, error: str = "") -> HTMLResponse:
    return HTMLResponse(PAGE.format(
        action="/signup" if signup else "/login",
        intro="Make an account. Your games and people are only yours." if signup else "Log in to play.",
        error=f'<div class="err">{html.escape(error)}</div>' if error else "",
        pw="new-password" if signup else "current-password",
        invite='<input name="invite" placeholder="invite code" required>' if signup else "",
        button="Make account" if signup else "Log in",
        other='Have one? <a href="/login">Log in</a>' if signup else 'New? <a href="/signup">Make an account</a>'),
        status_code=400 if error else 200)


def _logged_in(name: str) -> RedirectResponse:
    r = RedirectResponse("/", status_code=303)
    r.set_cookie(COOKIE, make_cookie(name), max_age=DAYS * 86400, httponly=True, samesite="lax",
                 secure=os.environ.get("REHEARSAL_HTTPS", "1") == "1")
    return r


@app.get("/login")
def login_page():
    return page(False)


@app.post("/login")
def login(name: str = Form(), password: str = Form()):
    name = name.strip().lower()
    return _logged_in(name) if check_password(name, password) else page(False, "Wrong name or password.")


@app.get("/signup")
def signup_page():
    return page(True)


@app.post("/signup")
def signup(name: str = Form(), password: str = Form(), invite: str = Form()):
    if not INVITE or not hmac.compare_digest(invite.strip().encode(), INVITE.encode()):
        return page(True, "That invite code isn't right.")
    name = name.strip().lower()
    why = make_account(name, password)
    return page(True, why) if why else _logged_in(name)


@app.get("/logout")
def logout():
    r = RedirectResponse("/login", status_code=303)
    r.delete_cookie(COOKIE)
    return r


@app.middleware("http")
async def _must_log_in(request: Request, call_next):
    """The web app's pages need a login; the login pages and /api (which answers 401 itself) don't."""
    p = request.url.path
    if p.startswith("/api/") or p in ("/login", "/signup", "/logout") or who(request):
        return await call_next(request)
    return RedirectResponse("/login", status_code=303)


if WEB:
    app.mount("/", StaticFiles(directory=WEB, html=True), name="web")
