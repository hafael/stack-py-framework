"""End-to-end simulated upgrade test (v1.0.0 -> v1.1.0) for an app with a custom Notes module."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from autum.cli.main import main as cli_main


def test_simulated_upgrade_v1_0_0_to_v1_1_0_preserves_notes_module(tmp_path: Path) -> None:
    # 1. Create a v1.0.0 project using `autum new` + `autum make:module Note`
    assert cli_main(["--root", str(tmp_path), "new", "Notes App", "--db", "postgres"]) == 0
    project_dir = tmp_path / "notes-app"
    backend_dir = project_dir / "backend"

    assert cli_main(["--root", str(project_dir), "make:module", "Note"]) == 0

    note_router = backend_dir / "app" / "routers" / "note.py"
    note_repo = backend_dir / "app" / "repositories" / "note_repository.py"
    assert note_router.exists()
    assert note_repo.exists()

    # Snapshot business module contents before upgrade
    router_before = note_router.read_text(encoding="utf-8")
    repo_before = note_repo.read_text(encoding="utf-8")

    # Add a verification script inside the project that boots the FastAPI app,
    # creates tables, registers a user, creates/reads a Note, and checks framework version.
    verify_script = project_dir / "verify_app.py"
    verify_script.write_text(
        '''import json
import os
import sys

os.environ.setdefault("SECRET_KEY", "upgrade_test_secret_key_32_chars_min")
os.environ.setdefault("DATABASE_URL", f"sqlite:///{os.environ['TEST_DB_PATH']}")

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "backend"))

import autum
from autum.database import get_engine
from fastapi.testclient import TestClient
from app.main import app
from app.models import Base

Base.metadata.create_all(bind=get_engine())

phase = sys.argv[1]
with TestClient(app) as client:
    health = client.get("/health")
    assert health.status_code == 200, health.text

    if phase == "v1.0.0":
        reg = client.post(
            "/auth/register",
            json={
                "username": "notes_user",
                "email": "notes@example.com",
                "password": "StrongPassword123!",
            },
        )
        assert reg.status_code == 200, reg.text

    login = client.post(
        "/auth/login",
        data={"username": "notes_user", "password": "StrongPassword123!"},
    )
    assert login.status_code == 200, login.text
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    if phase == "v1.0.0":
        created = client.post(
            "/notes/",
            json={"title": "First Note", "description": "Created on v1.0.0"},
            headers=headers,
        )
        assert created.status_code in (200, 201), created.text

    listed = client.get("/notes/", headers=headers)
    assert listed.status_code == 200, listed.text
    notes = listed.json()
    assert any(n["title"] == "First Note" for n in notes), notes

    if phase == "v1.1.0":
        created_v2 = client.post(
            "/notes/",
            json={"title": "Second Note", "description": "Created after upgrade to v1.1.0"},
            headers=headers,
        )
        assert created_v2.status_code in (200, 201), created_v2.text
        listed_after = client.get("/notes/", headers=headers).json()
        assert len(listed_after) == 2

    print(json.dumps({"version": autum.__version__, "notes_count": len(notes)}))
''',
        encoding="utf-8",
    )

    framework_src = Path(__file__).resolve().parents[1] / "src"
    db_path = tmp_path / "app.db"

    # 2. Run on v1.0.0
    v1_pkg_dir = tmp_path / "pkg_v1_0_0"
    shutil.copytree(framework_src, v1_pkg_dir)

    env_v1 = {
        **os.environ,
        "PYTHONPATH": str(v1_pkg_dir),
        "TEST_DB_PATH": str(db_path),
    }
    res_v1 = subprocess.run(
        [sys.executable, str(verify_script), "v1.0.0"],
        cwd=str(project_dir),
        env=env_v1,
        capture_output=True,
        text=True,
        check=True,
    )
    out_v1 = json.loads(res_v1.stdout.strip().splitlines()[-1])
    assert out_v1["version"] == "1.0.0"
    assert out_v1["notes_count"] == 1

    # 3. Simulate upgrading autum-framework to v1.1.0 (e.g. `pip install -U autum-framework`)
    v1_1_pkg_dir = tmp_path / "pkg_v1_1_0"
    shutil.copytree(framework_src, v1_1_pkg_dir)
    init_file = v1_1_pkg_dir / "autum" / "__init__.py"
    init_file.write_text(
        init_file.read_text(encoding="utf-8").replace('__version__ = "1.0.0"', '__version__ = "1.1.0"'),
        encoding="utf-8",
    )

    env_v1_1 = {
        **os.environ,
        "PYTHONPATH": str(v1_1_pkg_dir),
        "TEST_DB_PATH": str(db_path),
    }
    res_v1_1 = subprocess.run(
        [sys.executable, str(verify_script), "v1.1.0"],
        cwd=str(project_dir),
        env=env_v1_1,
        capture_output=True,
        text=True,
        check=True,
    )
    out_v1_1 = json.loads(res_v1_1.stdout.strip().splitlines()[-1])
    assert out_v1_1["version"] == "1.1.0"
    assert out_v1_1["notes_count"] == 1

    # 4. Business module files remain completely untouched
    assert note_router.read_text(encoding="utf-8") == router_before
    assert note_repo.read_text(encoding="utf-8") == repo_before
