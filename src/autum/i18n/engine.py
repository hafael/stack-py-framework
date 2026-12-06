from contextvars import ContextVar, Token
import json
from pathlib import Path
from typing import Any, Dict, List, Optional

DEFAULT_LOCALE = "en"
FRAMEWORK_LOCALES_DIR = Path(__file__).resolve().parent / "locales"

_request_locale: ContextVar[str] = ContextVar("request_locale", default=DEFAULT_LOCALE)
_translations: Dict[str, Dict[str, Any]] = {}
_locale_metadata: Dict[str, Dict[str, str]] = {}
_loaded: bool = False


def deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    """Recursively merge ``override`` into a shallow copy of ``base``."""
    merged: Dict[str, Any] = dict(base)
    for key, value in override.items():
        if key in merged and isinstance(merged[key], dict) and isinstance(value, dict):
            merged[key] = deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def _load_dir(target_dir: Path) -> None:
    if not target_dir.exists():
        return
    for file_path in sorted(target_dir.glob("*.json")):
        with file_path.open("r", encoding="utf-8") as f:
            data = json.load(f)

        meta = data.get("_meta", {})
        code = meta.get("code") or file_path.stem
        name = meta.get("name") or (
            _locale_metadata[code]["name"] if code in _locale_metadata else code
        )
        if code in _translations:
            _translations[code] = deep_merge(_translations[code], data)
        else:
            _translations[code] = data
        _locale_metadata[code] = {"code": code, "name": name}


def load_translations(
    locales_dir: Optional[Path] = None,
    *,
    app_locales_dir: Optional[Path] = None,
    framework_locales_dir: Optional[Path] = None,
) -> None:
    """Load framework locales and optionally deep-merge application overrides.

    For backward compatibility, passing positional ``locales_dir`` loads only
    that directory when ``app_locales_dir`` is not specified. When
    ``app_locales_dir`` is provided (or no directory is passed), the built-in
    framework locales are loaded first and ``app_locales_dir`` overrides are
    deep-merged on top.
    """
    global _loaded
    _translations.clear()
    _locale_metadata.clear()

    if locales_dir is not None and app_locales_dir is None:
        _load_dir(locales_dir)
    else:
        _load_dir(framework_locales_dir or FRAMEWORK_LOCALES_DIR)
        if app_locales_dir is not None:
            _load_dir(app_locales_dir)

    _loaded = True


def _ensure_loaded() -> None:
    if not _loaded:
        load_translations()


def get_supported_locales() -> List[Dict[str, str]]:
    """Return metadata for all loaded locales, with the default locale first."""
    _ensure_loaded()
    locales = list(_locale_metadata.values())
    locales.sort(key=lambda item: (item["code"] != DEFAULT_LOCALE, item["code"]))
    return locales


def is_supported_locale(code: Optional[str]) -> bool:
    """Check whether a locale code is supported."""
    _ensure_loaded()
    return bool(code and code in _translations)


def _match_locale_tag(tag: str) -> Optional[str]:
    """Match a single BCP-47 language tag against loaded locales."""
    cleaned = tag.strip().replace("_", "-")
    if not cleaned or cleaned == "*":
        return None

    lower_map = {code.lower(): code for code in _translations}
    if cleaned.lower() in lower_map:
        return lower_map[cleaned.lower()]

    base = cleaned.split("-", 1)[0].lower()
    if base in lower_map:
        return lower_map[base]

    for code in _translations:
        if code.split("-", 1)[0].lower() == base:
            return code

    return None


def normalize_locale(accept_language: Optional[str]) -> str:
    """Resolve an Accept-Language header or locale string to a supported locale."""
    _ensure_loaded()
    if not accept_language:
        return DEFAULT_LOCALE

    candidates: List[tuple[float, str]] = []
    for part in accept_language.split(","):
        segments = [seg.strip() for seg in part.split(";") if seg.strip()]
        if not segments:
            continue
        tag = segments[0]
        quality = 1.0
        for seg in segments[1:]:
            if seg.startswith("q="):
                try:
                    quality = float(seg[2:])
                except ValueError:
                    quality = 0.0
        candidates.append((quality, tag))

    candidates.sort(key=lambda item: item[0], reverse=True)
    for _, tag in candidates:
        matched = _match_locale_tag(tag)
        if matched:
            return matched

    return DEFAULT_LOCALE


def get_current_locale() -> str:
    """Return the active locale for the current request context."""
    return _request_locale.get()


def set_current_locale(locale: Optional[str]) -> Token[str]:
    """Set the active locale for the current request context."""
    resolved = (
        locale
        if (locale is not None and is_supported_locale(locale))
        else normalize_locale(locale)
    )
    return _request_locale.set(resolved)


def reset_current_locale(token: Token[str]) -> None:
    """Reset the active locale context variable using its token."""
    _request_locale.reset(token)


def _resolve_key(data: Dict[str, Any], key: str) -> Optional[str]:
    current: Any = data
    for part in key.split("."):
        if not isinstance(current, dict) or part not in current:
            return None
        current = current[part]
    return current if isinstance(current, str) else None


def t(key: str, locale: Optional[str] = None, **kwargs: Any) -> str:
    """Translate a dot-separated key using the active or specified locale."""
    _ensure_loaded()
    target_locale = (
        locale
        if (locale is not None and is_supported_locale(locale))
        else get_current_locale()
    )

    message = _resolve_key(_translations.get(target_locale, {}), key)
    if message is None and target_locale != DEFAULT_LOCALE:
        message = _resolve_key(_translations.get(DEFAULT_LOCALE, {}), key)
    if message is None:
        return key

    if kwargs:
        try:
            return message.format(**kwargs)
        except KeyError:
            return message
    return message
