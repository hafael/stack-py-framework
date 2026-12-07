# autum-framework

> [Documentation (GitHub Pages)](https://hafael.github.io/autum-stack-py/) · [GitHub Repository](https://github.com/hafael/autum-stack-py) · [PyPI](https://pypi.org/project/autum-framework/)

Reusable Python/FastAPI core framework for **Autum Stack Py** applications. Provides the application factory, configuration, SQLAlchemy base/repositories, authentication & security hardening, pluggable storage, i18n, structured observability, and the `autum` CLI.

---

## Installation

```bash
pip install autum-framework
```

Optional extras:

```bash
# Redis rate limiting / Celery broker support
pip install "autum-framework[redis]"

# AWS S3 / Cloudflare R2 / MinIO storage driver
pip install "autum-framework[s3]"

# Google Cloud Storage driver
pip install "autum-framework[gcs]"

# Sentry error tracking
pip install "autum-framework[sentry]"
```

Requires **Python >= 3.11**.

---

## Quickstart

```python
from pathlib import Path
from autum import AutumSettings, configure_settings, create_app

class Settings(AutumSettings):
    LOG_DIR: str = "./logs"

    def validate(self) -> None:
        self.validate_security()

settings = Settings()
configure_settings(settings)
settings.validate()

app = create_app(
    settings=settings,
    app_locales_dir=Path(__file__).resolve().parent / "locales",
    validate_settings=False,
)
```

For full customization with custom SQLAlchemy models (`user_model`, `api_key_model`, `refresh_token_model`, `audit_log_model`), domain routers, and static uploads, see the [Autum Stack Py Documentation](https://hafael.github.io/autum-stack-py/).

---

## Included Modules

- **`autum.app`**: `create_app()` factory wiring CORS, TrustedHost, security headers, request IDs, healthcheck, auth, admin, and log ingestion routers.
- **`autum.config`**: `AutumSettings` (`pydantic-settings`), `configure_settings()`, `get_settings()`, and production security validation (`validate_security()`).
- **`autum.database` & `autum.repositories`**: `Base`, `TimestampMixin`, `init_db()`, `get_db()`, `normalize_database_url()`, and generic `BaseRepository`.
- **`autum.auth`**: JWT access tokens, rotating refresh tokens (HTTP-only cookies + CSRF), API keys, user mixins, and auth/admin routers.
- **`autum.security`**: Password policy & bcrypt hashing, in-memory/Redis rate limiting & account lockout, token utilities, and EXIF-stripping image upload validation.
- **`autum.storage`**: Pluggable storage service supporting local filesystem, S3-compatible object storage, and Google Cloud Storage.
- **`autum.i18n`**: JSON locale engine with framework defaults and application-level overrides.
- **`autum.observability`**: JSON structured logging with secret redaction, audit log helpers, Sentry integration, and frontend log ingestion endpoint.
- **`autum.cli`**: Integrated project CLI (`autum`).
- **`autum.nitro`**: AI-assisted development toolkit (tailored guidelines, `.agents/skills`, and `stdio` MCP server).

---

## CLI (`autum`)

| Command | Description |
| :--- | :--- |
| `autum new` | Scaffold a new Autum Stack Py project |
| `autum init` | Interactive setup wizard (`.env`, `SECRET_KEY`, manifest, `package.json`) |
| `autum key:generate` | Generate a new `SECRET_KEY` in `.env` |
| `autum migrate` | Run Alembic database migrations |
| `autum rollback` | Rollback Alembic migrations |
| `autum seed` | Run database seeders |
| `autum test` | Run backend and frontend test suites |
| `autum make:module <Name>` | Scaffold a full-stack CRUD module (or `--api-only`) |
| `autum publish --tag <tag>` | Publish framework assets (`locales`, `emails`, `infra`, `config`, `migrations`) |
| `autum nitro:install` | Install AI guidelines, Agent Skills (`.agents/skills`), and MCP config (`.mcp.json`) |
| `autum nitro:update` | Refresh Nitro guidelines and skills while preserving `.ai/rules/` |
| `autum nitro:mcp` | Start the Autum Nitro MCP server over `stdio` |

---

## Documentation & License

- **Documentation:** [https://hafael.github.io/autum-stack-py/](https://hafael.github.io/autum-stack-py/)
- **Source & Issues:** [https://github.com/hafael/autum-stack-py](https://github.com/hafael/autum-stack-py)
- **License:** MIT
