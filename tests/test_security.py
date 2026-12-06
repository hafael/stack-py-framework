import asyncio
from io import BytesIO
from types import SimpleNamespace

from fastapi import HTTPException, UploadFile
from PIL import Image
import pytest

from autum.config import AutumSettings
from autum.security import (
    AccountLockoutTracker,
    InMemoryRateLimiter,
    create_access_token,
    create_email_verification_token,
    create_password_reset_token,
    generate_api_key,
    generate_refresh_token,
    get_api_key_prefix,
    get_client_ip,
    get_password_hash,
    get_secure_filename,
    hash_token,
    is_trusted_proxy,
    validate_image_file,
    verify_access_token,
    verify_email_verification_token,
    verify_password,
    verify_password_reset_token,
    verify_token,
)


def test_password_hashing():
    hashed = get_password_hash("secret-pass")
    assert hashed != "secret-pass"
    assert verify_password("secret-pass", hashed) is True
    assert verify_password("wrong-pass", hashed) is False


def test_jwt_tokens_with_explicit_settings():
    cfg = AutumSettings(SECRET_KEY="super-secret-test-key-32-chars-minimum")
    token = create_access_token("user-42", token_version=3, settings=cfg)
    assert verify_access_token(token, settings=cfg) == ("user-42", 3)
    assert verify_token(token, settings=cfg) == "user-42"

    other_cfg = AutumSettings(SECRET_KEY="different-secret-key-32-chars-min")
    assert verify_access_token(token, settings=other_cfg) is None

    reset_tok = create_password_reset_token("a@b.com", "hashed", settings=cfg)
    assert verify_access_token(reset_tok, settings=cfg) is None
    res = verify_password_reset_token(reset_tok, settings=cfg)
    assert res is not None and res[0] == "a@b.com"

    email_tok = create_email_verification_token("a@b.com", settings=cfg)
    assert verify_email_verification_token(email_tok, settings=cfg) == "a@b.com"


def test_api_key_and_refresh_tokens():
    api_key = generate_api_key()
    assert api_key.startswith("ak_live_")
    assert get_api_key_prefix(api_key).endswith("...")

    rt = generate_refresh_token()
    assert rt.startswith("rt_")
    assert len(hash_token(rt)) == 64


def test_rate_limiter_and_lockout():
    limiter = InMemoryRateLimiter()
    limiter.check("login:1.2.3.4", max_requests=2, window_seconds=60)
    limiter.check("login:1.2.3.4", max_requests=2, window_seconds=60)
    with pytest.raises(HTTPException) as exc:
        limiter.check("login:1.2.3.4", max_requests=2, window_seconds=60)
    assert exc.value.status_code == 429

    cfg = AutumSettings(
        ACCOUNT_LOCKOUT_ENABLED=True,
        ACCOUNT_LOCKOUT_MAX_ATTEMPTS=2,
        ACCOUNT_LOCKOUT_WINDOW_SECONDS=60,
        ACCOUNT_LOCKOUT_DURATION_SECONDS=60,
    )
    tracker = AccountLockoutTracker(settings=cfg)
    tracker.record_failure("User@Example.com")
    tracker.check_locked("user@example.com")
    tracker.record_failure("user@example.com")
    with pytest.raises(HTTPException) as lock_exc:
        tracker.check_locked("user@example.com")
    assert lock_exc.value.status_code == 429
    tracker.clear("user@example.com")
    tracker.check_locked("user@example.com")


def test_trusted_proxy_and_client_ip():
    assert is_trusted_proxy("127.0.0.1", trusted_proxies="127.0.0.1,10.0.0.0/8") is True
    assert is_trusted_proxy("8.8.8.8", trusted_proxies="127.0.0.1,10.0.0.0/8") is False

    req = SimpleNamespace(
        client=SimpleNamespace(host="127.0.0.1"),
        headers={"X-Forwarded-For": "203.0.113.5, 127.0.0.1"},
    )
    assert get_client_ip(req, trusted_proxies="127.0.0.1") == "203.0.113.5"

    untrusted_req = SimpleNamespace(
        client=SimpleNamespace(host="198.51.100.9"),
        headers={"X-Forwarded-For": "203.0.113.5"},
    )
    assert get_client_ip(untrusted_req, trusted_proxies="127.0.0.1") == "198.51.100.9"


def test_validate_image_file_and_secure_filename():
    async def _run():
        buf = BytesIO()
        Image.new("RGB", (64, 64), color="red").save(buf, format="PNG")
        buf.seek(0)
        upload = UploadFile(filename="avatar.png", file=buf)

        cleaned = await validate_image_file(upload, max_size_mb=1, min_width=32, min_height=32)
        assert len(cleaned) > 0

        bad_upload = UploadFile(filename="bad.png", file=BytesIO(b"not-an-image"))
        with pytest.raises(HTTPException) as exc:
            await validate_image_file(bad_upload)
        assert exc.value.status_code == 400

    asyncio.run(_run())

    fname = get_secure_filename("../../etc/passwd", "png")
    assert fname.endswith(".png")
    assert ".." not in fname
