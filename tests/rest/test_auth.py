def test_login_success(client, seed_users):
    r = client.post("/api/auth/login", json={"username": "alice", "password": "alice123"})
    assert r.status_code == 200
    data = r.json()
    assert "token" in data
    assert data["user"]["id"] == "alice"
    assert data["user"]["role"] == "accountant"


def test_login_wrong_password(client, seed_users):
    r = client.post("/api/auth/login", json={"username": "alice", "password": "wrong"})
    assert r.status_code == 401


def test_login_unknown_user(client, seed_users):
    r = client.post("/api/auth/login", json={"username": "nobody", "password": "x"})
    assert r.status_code == 401


def test_me_with_valid_token(client, seed_users, alice_token):
    r = client.get("/api/auth/me", headers={"Authorization": f"Bearer {alice_token}"})
    assert r.status_code == 200
    assert r.json()["id"] == "alice"


def test_me_without_token(client):
    r = client.get("/api/auth/me")
    assert r.status_code == 401


def test_me_with_invalid_token(client):
    r = client.get("/api/auth/me", headers={"Authorization": "Bearer not.a.jwt"})
    assert r.status_code == 401
