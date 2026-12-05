"""Smoke test: the app serves a page."""

from __future__ import annotations

from django.test import Client


def test_home_page_returns_a_page(client: Client) -> None:
    response = client.get("/")

    assert response.status_code == 200
    assert "<title>Patron</title>" in response.text
