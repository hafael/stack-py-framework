import json
import logging

from autum.i18n import (
    get_supported_locales,
    load_translations,
    normalize_locale,
    reset_current_locale,
    set_current_locale,
    t,
)
from autum.observability import (
    JsonLogFormatter,
    RequestIdFilter,
    request_id_ctx,
    sanitize_log_value,
)
from autum.storage import LocalStorageDriver, StorageService, get_storage_service
from autum.config import AutumSettings


def test_i18n_framework_defaults_and_app_override(tmp_path):
    load_translations()
    codes = [item["code"] for item in get_supported_locales()]
    assert "en" in codes
    assert "pt-BR" in codes
    assert "es" in codes

    assert normalize_locale("pt-BR,pt;q=0.9,en;q=0.8") == "pt-BR"

    app_locales = tmp_path / "locales"
    app_locales.mkdir()
    (app_locales / "en.json").write_text(
        json.dumps({"_meta": {"code": "en", "name": "English"}, "app": {"title": "My App"}}),
        encoding="utf-8",
    )

    try:
        load_translations(app_locales_dir=app_locales)
        token = set_current_locale("en")
        try:
            assert t("app.title") == "My App"
            # Built-in framework keys remain available after deep merge
            assert t("auth.rate_limit_exceeded") != "auth.rate_limit_exceeded"
        finally:
            reset_current_locale(token)
    finally:
        load_translations()


def test_json_log_formatter_redacts_secrets_and_includes_request_id():
    sanitized = sanitize_log_value({"password": "123", "nested": {"api_key": "abc", "ok": 1}})
    assert sanitized == {"password": "[REDACTED]", "nested": {"api_key": "[REDACTED]", "ok": 1}}

    formatter = JsonLogFormatter()
    token = request_id_ctx.set("req-123")
    try:
        record = logging.LogRecord(
            name="autum.test",
            level=logging.INFO,
            pathname=__file__,
            lineno=1,
            msg="hello",
            args=(),
            exc_info=None,
        )
        record.token = "secret-jwt"
        RequestIdFilter().filter(record)
        parsed = json.loads(formatter.format(record))
        assert parsed["request_id"] == "req-123"
        assert parsed["token"] == "[REDACTED]"
        assert parsed["message"] == "hello"
    finally:
        request_id_ctx.reset(token)


def test_local_storage_driver_and_factory(tmp_path):
    cfg = AutumSettings(
        STORAGE_DRIVER="local",
        STORAGE_LOCAL_DIR=str(tmp_path / "uploads"),
        STORAGE_LOCAL_BASE_URL="/static",
    )
    svc = get_storage_service(settings=cfg)
    assert isinstance(svc, StorageService)
    assert isinstance(svc.driver, LocalStorageDriver)

    url = svc.save("avatars/test.txt", b"hello")
    assert url == "/static/avatars/test.txt"
    assert (tmp_path / "uploads" / "avatars" / "test.txt").read_bytes() == b"hello"

    svc.delete("avatars/test.txt")
    assert not (tmp_path / "uploads" / "avatars" / "test.txt").exists()
