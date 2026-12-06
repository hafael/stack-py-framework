import json
from pathlib import Path
from typing import List

from .publish import publish_assets


def _render_models_py() -> str:
    return '''from autum.auth import (
    AbstractUserMixin,
    APIKeyMixin,
    AuditLogMixin,
    RefreshTokenMixin,
)
from autum.database import Base


class User(AbstractUserMixin, Base):
    __tablename__ = "users"


class APIKey(APIKeyMixin, Base):
    __tablename__ = "api_keys"


class RefreshToken(RefreshTokenMixin, Base):
    __tablename__ = "refresh_tokens"


class AuditLog(AuditLogMixin, Base):
    __tablename__ = "audit_logs"
'''


def _render_main_py() -> str:
    return '''from pathlib import Path

from autum import create_app

from .config import settings
from .models import APIKey, AuditLog, RefreshToken, User

app = create_app(
    settings=settings,
    user_model=User,
    api_key_model=APIKey,
    refresh_token_model=RefreshToken,
    audit_log_model=AuditLog,
    init_database=True,
    app_locales_dir=Path(__file__).resolve().parent / "locales",
)

# [autum:routers]
'''


def _render_alembic_env_py() -> str:
    return '''from logging.config import fileConfig
import os
from pathlib import Path

from alembic import context
from autum.database import normalize_database_url
from autum.migrations import configure_alembic_version_locations
from sqlalchemy import engine_from_config, pool

from app.models import Base

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

configure_alembic_version_locations(
    config,
    app_versions_dir=Path(__file__).resolve().parent / "versions",
)
target_metadata = Base.metadata


def get_url() -> str:
    return normalize_database_url(
        os.getenv("DATABASE_URL", "postgresql://admin:secret@db:5432/autum_app_db")
    )


def run_migrations_offline() -> None:
    context.configure(
        url=get_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    configuration = config.get_section(config.config_ini_section) or {}
    configuration["sqlalchemy.url"] = get_url()
    connectable = engine_from_config(
        configuration,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
'''


def _render_router_ts() -> str:
    return '''import { createRouter, createWebHistory } from 'vue-router'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    // [autum:routes]
  ],
})

export default router
'''


def scaffold_new_project(
    target_dir: Path,
    project_name: str,
    *,
    proj_slug: str,
    db: str = "postgres",
) -> List[Path]:
    """Create a clean Autum skeleton project in ``target_dir``."""
    if target_dir.exists() and any(target_dir.iterdir()):
        raise FileExistsError(f"Target directory '{target_dir}' already exists and is not empty.")

    target_dir.mkdir(parents=True, exist_ok=True)
    created: List[Path] = []

    db_driver = "pymysql>=1.1.0" if db in {"mysql", "mariadb"} else "psycopg2-binary>=2.9.9"
    requirements = "\n".join(
        [
            "autum-framework>=1.0.0,<2.0.0",
            "uvicorn[standard]>=0.30.0",
            "alembic>=1.13.1",
            db_driver,
            "",
        ]
    )

    frontend_pkg = {
        "name": f"{proj_slug}-frontend",
        "version": "0.1.0",
        "private": True,
        "type": "module",
        "dependencies": {
            "@autum/stack-py-vue": "^1.0.0",
            "axios": "^1.7.0",
            "pinia": "^2.2.0",
            "vue": "^3.4.0",
            "vue-i18n": "^9.13.0",
            "vue-router": "^4.4.0",
        },
    }

    manifest = {
        "name": project_name,
        "short_name": project_name[:12].strip() or proj_slug[:12],
        "description": f"{project_name} — Powered by Autum Stack Py",
    }

    files: dict[Path, str] = {
        target_dir / "backend" / "requirements.txt": requirements,
        target_dir / "backend" / "app" / "__init__.py": "",
        target_dir / "backend" / "app" / "models.py": _render_models_py(),
        target_dir / "backend" / "app" / "main.py": _render_main_py(),
        target_dir / "backend" / "alembic" / "env.py": _render_alembic_env_py(),
        target_dir / "backend" / "alembic" / "versions" / ".gitkeep": "",
        target_dir / "frontend" / "package.json": json.dumps(frontend_pkg, indent=2) + "\n",
        target_dir / "frontend" / "public" / "manifest.json": json.dumps(manifest, indent=2) + "\n",
        target_dir / "frontend" / "src" / "router" / "index.ts": _render_router_ts(),
    }

    for path, content in files.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        created.append(path)

    written_cfg, _ = publish_assets(target_dir, "config", force=True)
    created.extend(written_cfg)

    return created
