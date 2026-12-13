import re
import urllib.error

import pytest

from app import create_app


def offline_fetch(url, timeout=6):
    raise urllib.error.URLError("no network in tests")


@pytest.fixture
def app(tmp_path):
    return create_app(
        {
            "TESTING": True,
            "DB_PATH": str(tmp_path / "test.db"),
            "SOURCE_FETCH": offline_fetch,
        }
    )


@pytest.fixture
def client(app):
    return app.test_client()


def token(client, path="/login"):
    html = client.get(path).get_data(as_text=True)
    return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)


def signup(client, email="a@example.com", password="password123"):
    return client.post(
        "/signup",
        data={
            "email": email,
            "password": password,
            "csrf_token": token(client, "/signup"),
        },
    )


def login(client, email, password):
    return client.post(
        "/login",
        data={"email": email, "password": password, "csrf_token": token(client)},
    )


def ask(client, question, web=True):
    data = {"q": question, "csrf_token": token(client, "/research")}
    if web:
        data["web"] = "on"
    return client.post("/research", data=data)


def test_healthz(client):
    assert client.get("/healthz").get_json() == {"status": "ok"}


def test_dashboard_requires_login(client):
    resp = client.get("/")
    assert resp.status_code == 302 and resp.headers["Location"].endswith("/login")


def test_post_without_csrf_is_rejected(client):
    resp = client.post(
        "/login", data={"email": "demo@example.com", "password": "demo1234"}
    )
    assert resp.status_code == 400


def test_demo_account_is_seeded_with_two_reports(client):
    assert login(client, "demo@example.com", "demo1234").status_code == 302
    html = client.get("/reports").get_data(as_text=True)
    assert html.count('.md"') == 2  # one Markdown link per seeded report
    dash = client.get("/").get_data(as_text=True)
    assert "<svg" in dash and "Offline corpus" in dash


def test_bad_login(client):
    html = login(client, "demo@example.com", "wrong").get_data(as_text=True)
    assert "incorrect" in html


def test_signup_validation_and_duplicates(client):
    resp = client.post(
        "/signup",
        data={
            "email": "x@example.com",
            "password": "short",
            "csrf_token": token(client, "/signup"),
        },
    )
    assert "at least 8" in resp.get_data(as_text=True)
    assert signup(client).status_code == 302
    client.post("/logout", data={"csrf_token": token(client, "/")})
    assert "already exists" in signup(client).get_data(as_text=True)


def test_password_is_hashed(app):
    store = app.extensions["store"]
    store.create_user("h@example.com", "password123")
    with store._conn() as db:
        row = db.execute(
            "SELECT password_hash FROM users WHERE email='h@example.com'"
        ).fetchone()
    assert row[0].startswith("pbkdf2:sha256") and "password123" not in row[0]


def test_research_flow_with_network_down(client):
    signup(client)
    resp = ask(client, "How do vector databases search embeddings?")
    assert resp.status_code == 302
    html = client.get(resp.headers["Location"]).get_data(as_text=True)
    assert "Key findings" in html and 'class="cite"' in html
    assert "Wikipedia: unavailable" in html and "arXiv: unavailable" in html
    assert "Embeddings and vector databases" in html


def test_question_length_validated(client):
    signup(client)
    assert "between 5 and 300" in ask(client, "hi").get_data(as_text=True)


def test_reports_are_isolated_between_users(client):
    signup(client, "owner@example.com")
    report_url = ask(client, "What is TF-IDF used for?", web=False).headers["Location"]
    rid = report_url.rsplit("/", 1)[1]
    client.post("/logout", data={"csrf_token": token(client, "/")})

    signup(client, "other@example.com")
    assert client.get(report_url).status_code == 404
    assert client.get(f"/reports/{rid}.md").status_code == 404
    resp = client.post(
        f"/reports/{rid}/delete", data={"csrf_token": token(client, "/")}
    )
    assert resp.status_code == 404
    assert "TF-IDF" not in client.get("/reports").get_data(as_text=True)


def test_export_and_delete(client):
    signup(client)
    rid = (
        ask(client, "What causes overfitting?", web=False)
        .headers["Location"]
        .rsplit("/", 1)[1]
    )
    md = client.get(f"/reports/{rid}.md")
    assert md.mimetype == "text/markdown"
    assert "attachment" in md.headers["Content-Disposition"]
    assert md.get_data(as_text=True).startswith("# What causes overfitting?")

    resp = client.post(
        f"/reports/{rid}/delete", data={"csrf_token": token(client, "/")}
    )
    assert resp.status_code == 302
    assert client.get(f"/reports/{rid}").status_code == 404


def test_question_is_escaped(client):
    signup(client)
    url = ask(client, "<script>alert(1)</script> overfitting", web=False).headers[
        "Location"
    ]
    html = client.get(url).get_data(as_text=True)
    assert "<script>alert(1)</script>" not in html and "&lt;script&gt;" in html
