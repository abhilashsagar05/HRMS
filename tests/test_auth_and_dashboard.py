from app.models.user import User
from tests.conftest import login_as


def test_health_endpoint(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.get_json()["status"] == "healthy"


def test_unauthenticated_redirect(client):
    resp = client.get("/dashboard/")
    assert resp.status_code == 302
    assert "/auth/login" in resp.headers["Location"]


def test_role_logins_and_dashboards(client):
    resp = login_as(client, "headhr", "HeadHR@123")
    assert resp.status_code == 200
    assert b"Head HR Executive Dashboard" in resp.data
    client.get("/auth/logout")

    resp = login_as(client, "exechr", "ExecHR@123")
    assert resp.status_code == 200
    assert b"Executive HR Operations Dashboard" in resp.data
    client.get("/auth/logout")

    resp = login_as(client, "emp001", "Emp@1234")
    assert resp.status_code == 200
    assert b"Employee Self-Service Dashboard" in resp.data
    assert b"YULA-EMP-0001" in resp.data


def test_invalid_login_and_lockout(client, app):
    for _ in range(5):
        resp = client.post(
            "/auth/login",
            data={"username": "exechr", "password": "WrongPassword"},
            follow_redirects=True,
        )
        assert resp.status_code == 200

    with app.app_context():
        user = User.query.filter_by(username="exechr").first()
        assert user.failed_login_attempts >= 5
        assert user.is_locked() is True

    resp = client.post(
        "/auth/login",
        data={"username": "exechr", "password": "ExecHR@123"},
        follow_redirects=True,
    )
    assert resp.status_code == 429
    assert b"temporarily locked" in resp.data


def test_rbac_restrictions(client):
    # Employee cannot access HR user management, settings, or HR recruitment
    login_as(client, "emp001", "Emp@1234")
    assert client.get("/auth/users").status_code == 403
    assert client.get("/settings/").status_code == 403
    assert client.get("/settings/audit-logs").status_code == 403
    assert client.get("/recruitment/candidates").status_code == 403
    client.get("/auth/logout")

    # Executive HR cannot access Head HR-only admin pages
    login_as(client, "exechr", "ExecHR@123")
    assert client.get("/auth/users").status_code == 403
    assert client.get("/settings/").status_code == 403
    assert client.get("/settings/audit-logs").status_code == 403
