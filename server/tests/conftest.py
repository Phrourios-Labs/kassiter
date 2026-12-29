"""Tests talk to the app the way a browser on this machine does."""

import functools

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(autouse=True)
def loopback_client(monkeypatch):
    monkeypatch.setattr(
        TestClient,
        "__init__",
        functools.partialmethod(TestClient.__init__, base_url="http://127.0.0.1:8768"),
    )
