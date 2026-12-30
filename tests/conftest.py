"""Start each test with independent provider state, as for a new app process."""

import pytest

from app import provider


@pytest.fixture(autouse=True)
def reset_provider_state(monkeypatch):
    monkeypatch.setattr(provider, "_paused_until", {})
    monkeypatch.setattr(provider, "_last_timeout", {})
    monkeypatch.setattr(provider, "_recent", {})
    monkeypatch.setattr(provider, "_cache", provider.OrderedDict())
