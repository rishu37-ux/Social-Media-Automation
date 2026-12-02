"""Settings lookup falls back to the server environment when the portal store is unavailable."""
from app.core import integrations


def test_env_fallback_when_db_unreachable(monkeypatch):
    monkeypatch.setattr(integrations, "_load_portal_values", lambda: (_ for _ in ()).throw(OSError("no db")))
    integrations.invalidate_cache()
    monkeypatch.setattr(integrations.get_settings(), "pexels_api_key", "from-env")
    assert integrations.setting("pexels_api_key") == "from-env"
    assert integrations.source("pexels_api_key") == "server"
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "AKIAENV")
    assert integrations.setting("aws_access_key_id") == "AKIAENV"
    integrations.invalidate_cache()


def test_portal_value_wins_and_is_cached(monkeypatch):
    calls = []

    def load():
        calls.append(1)
        return {"pexels_api_key": "from-portal"}
    monkeypatch.setattr(integrations, "_load_portal_values", load)
    integrations.invalidate_cache()
    monkeypatch.setattr(integrations.get_settings(), "pexels_api_key", "from-env")
    assert integrations.setting("pexels_api_key") == "from-portal"
    assert integrations.source("pexels_api_key") == "portal"
    integrations.setting("pexels_api_key")
    assert len(calls) == 1  # cached
    integrations.invalidate_cache()
