"""The front door of a deployed copy: accounts, logins, and one game server per account (rehearsal/gate.py)."""

import pytest
from fastapi.testclient import TestClient

from rehearsal import gate


@pytest.fixture
def door(tmp_path, monkeypatch):
    monkeypatch.setattr(gate, "DATA", tmp_path)
    monkeypatch.setattr(gate, "INVITE", "letmein")
    monkeypatch.setenv("REHEARSAL_BACKEND", "mock")
    monkeypatch.setenv("REHEARSAL_HTTPS", "0")
    yield tmp_path
    for _, proc in gate._games.values():
        proc.terminate()
        proc.wait(10)
    gate._games.clear()


def test_accounts_need_the_invite_and_a_good_password(door):
    c = TestClient(gate.app, follow_redirects=False)
    assert c.get("/").headers["location"] == "/login"  # not logged in: the login page
    assert c.get("/api/state").status_code == 401
    assert "invite code isn" in c.post("/signup", data={"name": "ann", "password": "longenough", "invite": "nope"}).text
    assert "at least 8" in c.post("/signup", data={"name": "ann", "password": "short", "invite": "letmein"}).text
    assert "lower-case" in c.post("/signup", data={"name": "../x", "password": "longenough", "invite": "letmein"}).text
    assert c.post("/signup", data={"name": "Ann", "password": "longenough", "invite": "letmein"}).status_code == 303
    assert "taken" in c.post("/signup", data={"name": "ann", "password": "otherpass1", "invite": "letmein"}).text
    assert c.get("/account", follow_redirects=False).json() == {"name": "ann"}  # signing up logs you in
    c.get("/logout")
    c.cookies.clear()
    assert "Wrong name or password" in c.post("/login", data={"name": "ann", "password": "wrongpass1"}).text
    assert c.post("/login", data={"name": "ann", "password": "longenough"}).status_code == 303
    assert c.get("/account", follow_redirects=False).json() == {"name": "ann"}
    forged = c.cookies[gate.COOKIE].replace("ann.", "bob.", 1)
    c.cookies.clear()
    c.cookies.set(gate.COOKIE, forged)
    assert c.get("/account", follow_redirects=False).status_code == 303  # not logged in: off to /login


def test_each_account_has_its_own_game(door):
    ann, bob = TestClient(gate.app), TestClient(gate.app)
    ann.post("/signup", data={"name": "ann", "password": "longenough", "invite": "letmein"})
    bob.post("/signup", data={"name": "bob", "password": "longenough", "invite": "letmein"})
    ann.post("/api/reset", json={"scenario": "roommates"})
    bob.post("/api/reset", json={"scenario": "cafe"})
    assert ann.get("/api/state").json()["world"]["scenario_id"] == "roommates"
    assert bob.get("/api/state").json()["world"]["scenario_id"] == "cafe"
    assert (door / "users" / "ann" / "sessions").is_dir() and (door / "users" / "bob" / "sessions").is_dir()
    assert gate._games["ann"][0] != gate._games["bob"][0]
