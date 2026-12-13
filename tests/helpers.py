"""Account setup goes through the public API and captured confirmation emails."""

import re
import time

import requests

PASSWORD = "Correct horse battery staple 42"
NEW_PASSWORD = "Another long and memorable password 52"


def email_token(message):
    return re.search(r"#token=([A-Za-z0-9_-]+)", message.get_content()).group(1)


def register_and_login(client, username="routeuser"):
    data = {
        "username": username,
        "email": f"{username}@example.com",
        "password": PASSWORD,
    }
    response = client.post("/users/register", json=data)
    assert response.status_code == 201, response.text
    token = email_token(client.outbox[-1])
    assert client.post("/users/verify-email", json={"token": token}).status_code == 204
    login = client.post(
        "/users/login", json={"username": username, "password": PASSWORD}
    )
    assert login.status_code == 200, login.text
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    return client.get("/users/me", headers=headers).json(), headers


def captured_email(recipient, subject, timeout=10):
    base = "http://localhost:8025"
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        response = requests.get(
            f"{base}/api/v1/search", params={"query": f"to:{recipient}"}, timeout=2
        )
        response.raise_for_status()
        for message in response.json().get("messages", []):
            if subject in message["Subject"]:
                detail = requests.get(
                    f"{base}/api/v1/message/{message['ID']}", timeout=2
                )
                detail.raise_for_status()
                return detail.json()
        time.sleep(0.1)
    raise AssertionError(f"No captured email matching subject {subject!r}")


def captured_link(recipient, subject):
    message = captured_email(recipient, subject)
    return re.search(r"https?://[^\s]+#token=[A-Za-z0-9_-]+", message["Text"]).group(0)
