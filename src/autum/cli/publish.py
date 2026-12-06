from pathlib import Path
import shutil
from typing import List

from ..i18n.engine import FRAMEWORK_LOCALES_DIR
from ..migrations import FRAMEWORK_MIGRATIONS_DIR

PUBLISH_TAGS = ("locales", "emails", "infra", "config", "migrations")

_EMAIL_TEMPLATES: dict[str, str] = {
    "welcome.html": """<div style="background-color: #f8fafc; color: #0f172a; padding: 40px; font-family: sans-serif; text-align: center;">
  <div style="max-width: 520px; margin: 0 auto; background: #ffffff; padding: 32px; border-radius: 12px; border: 1px solid #e2e8f0;">
    <h1 style="color: #2563eb; margin-bottom: 16px;">{{ title }}</h1>
    <p style="font-size: 16px;">{{ greeting }}</p>
    <p style="color: #475569; line-height: 1.6;">{{ body }}</p>
    <div style="margin: 32px 0;">
      <a href="{{ link }}" style="background-color: #2563eb; color: #ffffff; padding: 12px 28px; text-decoration: none; font-weight: bold; border-radius: 8px; display: inline-block;">{{ cta }}</a>
    </div>
    <p style="font-size: 12px; color: #94a3b8;">{{ footer }}</p>
  </div>
</div>
""",
    "recovery.html": """<div style="background-color: #f8fafc; color: #0f172a; padding: 40px; font-family: sans-serif; text-align: center;">
  <div style="max-width: 520px; margin: 0 auto; background: #ffffff; padding: 32px; border-radius: 12px; border: 1px solid #e2e8f0;">
    <h1 style="color: #2563eb; margin-bottom: 16px;">{{ title }}</h1>
    <p style="font-size: 16px;">{{ greeting }}</p>
    <p style="color: #475569; line-height: 1.6;">{{ body }}</p>
    <div style="margin: 32px 0;">
      <a href="{{ reset_link }}" style="background-color: #2563eb; color: #ffffff; padding: 12px 28px; text-decoration: none; font-weight: bold; border-radius: 8px; display: inline-block;">{{ cta }}</a>
    </div>
    <p style="font-size: 12px; color: #94a3b8;">{{ footer }}</p>
  </div>
</div>
""",
    "verify.html": """<div style="background-color: #f8fafc; color: #0f172a; padding: 40px; font-family: sans-serif; text-align: center;">
  <div style="max-width: 520px; margin: 0 auto; background: #ffffff; padding: 32px; border-radius: 12px; border: 1px solid #e2e8f0;">
    <h1 style="color: #2563eb; margin-bottom: 16px;">{{ title }}</h1>
    <p style="font-size: 16px;">{{ greeting }}</p>
    <p style="color: #475569; line-height: 1.6;">{{ body }}</p>
    <div style="margin: 32px 0;">
      <a href="{{ verify_link }}" style="background-color: #2563eb; color: #ffffff; padding: 12px 28px; text-decoration: none; font-weight: bold; border-radius: 8px; display: inline-block;">{{ cta }}</a>
    </div>
    <p style="font-size: 12px; color: #94a3b8;">{{ footer }}</p>
  </div>
</div>
""",
}

_CONFIG_TEMPLATE = '''from autum.config import AutumSettings


class Settings(AutumSettings):
    """Application-specific settings extending AutumSettings."""


settings = Settings()
'''

_ENV_EXAMPLE_TEMPLATE = """ENV=development
PROJECT_NAME=autum_app
DOMAIN=localhost
SECRET_KEY=sua_chave_secreta_super_segura
DATABASE_URL=postgresql://admin:secret@db:5432/autum_app_db
SUPPORTED_LANGUAGES=en,pt-BR,es
"""

_BACKEND_DOCKERFILE_TEMPLATE = """FROM python:3.11-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
"""

_NGINX_PROD_TEMPLATE = """server {
    listen 80;
    server_name ${DOMAIN};

    location /api/ {
        proxy_pass http://api:8000/;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }

    location / {
        proxy_pass http://frontend:80;
    }
}
"""


def _write_if_allowed(dest: Path, content: str, force: bool) -> bool:
    if dest.exists() and not force:
        return False
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(content, encoding="utf-8")
    return True


def _copy_if_allowed(src: Path, dest: Path, force: bool) -> bool:
    if dest.exists() and not force:
        return False
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dest)
    return True


def publish_assets(root: Path, tag: str, force: bool = False) -> tuple[List[Path], List[Path]]:
    """Publish framework assets into ``root`` for the given ``tag``.

    Returns ``(written_paths, skipped_paths)``.
    """
    if tag not in PUBLISH_TAGS:
        raise ValueError(f"Unknown publish tag '{tag}'. Choose from: {', '.join(PUBLISH_TAGS)}")

    written: List[Path] = []
    skipped: List[Path] = []

    if tag == "locales":
        target_dir = root / "backend" / "app" / "locales"
        for src in sorted(FRAMEWORK_LOCALES_DIR.glob("*.json")):
            dest = target_dir / src.name
            (written if _copy_if_allowed(src, dest, force) else skipped).append(dest)

    elif tag == "emails":
        target_dir = root / "backend" / "app" / "templates" / "emails"
        for filename, content in _EMAIL_TEMPLATES.items():
            dest = target_dir / filename
            (written if _write_if_allowed(dest, content, force) else skipped).append(dest)

    elif tag == "config":
        cfg_dest = root / "backend" / "app" / "config.py"
        (written if _write_if_allowed(cfg_dest, _CONFIG_TEMPLATE, force) else skipped).append(cfg_dest)
        env_dest = root / ".env-example"
        (written if _write_if_allowed(env_dest, _ENV_EXAMPLE_TEMPLATE, force) else skipped).append(env_dest)

    elif tag == "infra":
        dockerfile_dest = root / "backend" / "Dockerfile"
        (written if _write_if_allowed(dockerfile_dest, _BACKEND_DOCKERFILE_TEMPLATE, force) else skipped).append(dockerfile_dest)
        nginx_dest = root / "nginx" / "prod.conf.template"
        (written if _write_if_allowed(nginx_dest, _NGINX_PROD_TEMPLATE, force) else skipped).append(nginx_dest)

    elif tag == "migrations":
        target_dir = root / "backend" / "alembic" / "versions"
        for src in sorted(FRAMEWORK_MIGRATIONS_DIR.glob("autum_*.py")):
            dest = target_dir / src.name
            (written if _copy_if_allowed(src, dest, force) else skipped).append(dest)

    return written, skipped
