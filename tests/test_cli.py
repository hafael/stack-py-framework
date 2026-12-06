import json
from pathlib import Path

from autum.cli.main import main


def test_publish_tags_and_force(tmp_path: Path):
    assert main(["--root", str(tmp_path), "publish", "--tag=locales"]) == 0
    en_locale = tmp_path / "backend" / "app" / "locales" / "en.json"
    assert en_locale.exists()

    en_locale.write_text('{"custom": true}\n', encoding="utf-8")
    assert main(["--root", str(tmp_path), "publish", "--tag=locales"]) == 0
    assert "custom" in en_locale.read_text(encoding="utf-8")

    assert main(["--root", str(tmp_path), "publish", "--tag=locales", "--force"]) == 0
    assert "custom" not in en_locale.read_text(encoding="utf-8")

    assert main(["--root", str(tmp_path), "publish", "--tag=emails"]) == 0
    assert (tmp_path / "backend" / "app" / "templates" / "emails" / "welcome.html").exists()

    assert main(["--root", str(tmp_path), "publish", "--tag=config"]) == 0
    assert (tmp_path / "backend" / "app" / "config.py").exists()

    assert main(["--root", str(tmp_path), "publish", "--tag=infra"]) == 0
    assert (tmp_path / "backend" / "Dockerfile").exists()
    assert (tmp_path / "nginx" / "prod.conf.template").exists()

    assert main(["--root", str(tmp_path), "publish", "--tag=migrations"]) == 0
    assert any((tmp_path / "backend" / "alembic" / "versions").glob("autum_*.py"))


def test_new_project_and_make_module_uses_public_autum_imports(tmp_path: Path):
    assert main(["--root", str(tmp_path), "new", "Acme Notes", "--db", "postgres"]) == 0

    project_root = tmp_path / "acme-notes"
    assert (project_root / "backend" / "requirements.txt").exists()
    assert "autum-framework" in (project_root / "backend" / "requirements.txt").read_text(encoding="utf-8")
    assert (project_root / "backend" / "app" / "main.py").exists()
    assert (project_root / "backend" / "app" / "models.py").exists()
    assert (project_root / "backend" / "alembic" / "env.py").exists()
    assert (project_root / ".env").exists()

    pkg = json.loads((project_root / "frontend" / "package.json").read_text(encoding="utf-8"))
    assert "@autum/stack-py-vue" in pkg["dependencies"]

    # Now scaffold a module inside the newly created project
    assert main(["--root", str(project_root), "make:module", "Note"]) == 0

    repo_code = (project_root / "backend" / "app" / "repositories" / "note_repository.py").read_text(
        encoding="utf-8"
    )
    assert "from autum.repositories import BaseRepository" in repo_code

    router_code = (project_root / "backend" / "app" / "routers" / "note.py").read_text(
        encoding="utf-8"
    )
    assert "from autum.auth.deps import get_current_user" in router_code
    assert "le=100" in router_code
    assert "response_model=List[NoteResponse]" in router_code
