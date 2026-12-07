"""Project stack detection for Autum Nitro."""

from dataclasses import dataclass, field
import json
from pathlib import Path
import platform
import re
from typing import Dict, List, Optional

from autum import __version__ as autum_version


@dataclass
class ProjectProfile:
    """Detected stack and configuration metadata for an Autum Stack Py workspace."""

    root: Path
    project_name: str
    autum_framework_version: str
    python_version: str
    db_engine: str = "postgres"
    languages: List[str] = field(default_factory=lambda: ["en", "pt-BR", "es"])
    has_backend: bool = False
    has_frontend: bool = False
    has_autum_wrapper: bool = False
    autum_vue_version: Optional[str] = None
    backend_packages: Dict[str, str] = field(default_factory=dict)
    frontend_packages: Dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict:
        """Return a JSON-serializable summary of the detected profile."""
        return {
            "project_name": self.project_name,
            "root": str(self.root),
            "autum_framework_version": self.autum_framework_version,
            "autum_vue_version": self.autum_vue_version,
            "python_version": self.python_version,
            "db_engine": self.db_engine,
            "languages": self.languages,
            "has_backend": self.has_backend,
            "has_frontend": self.has_frontend,
            "has_autum_wrapper": self.has_autum_wrapper,
            "backend_packages": self.backend_packages,
            "frontend_packages": self.frontend_packages,
        }


def _parse_env(env_path: Path) -> Dict[str, str]:
    values: Dict[str, str] = {}
    if not env_path.is_file():
        return values
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        values[key.strip()] = val.strip().strip('"').strip("'")
    return values


def _parse_requirements(req_path: Path) -> Dict[str, str]:
    packages: Dict[str, str] = {}
    if not req_path.is_file():
        return packages
    for raw_line in req_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.split("#", 1)[0].strip()
        if not line or line.startswith("-"):
            continue
        match = re.match(r"^([A-Za-z0-9_.-]+(?:\[[^\]]+\])?)\s*(.*)$", line)
        if match:
            name = match.group(1).split("[", 1)[0]
            spec = match.group(2).strip() or "*"
            packages[name] = spec
    return packages


def _parse_package_json(pkg_path: Path) -> tuple[Optional[str], Dict[str, str]]:
    if not pkg_path.is_file():
        return None, {}
    try:
        data = json.loads(pkg_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None, {}
    deps: Dict[str, str] = {}
    for section in ("dependencies", "devDependencies"):
        section_data = data.get(section)
        if isinstance(section_data, dict):
            for k, v in section_data.items():
                deps[str(k)] = str(v)
    name = data.get("name")
    return (str(name) if name else None), deps


def detect_project(root: Path) -> ProjectProfile:
    """Inspect *root* to build a ProjectProfile for Autum Nitro."""
    resolved = root.resolve()
    env_vars = _parse_env(resolved / ".env")
    if not env_vars:
        env_vars = _parse_env(resolved / ".env-example")

    backend_pkgs = _parse_requirements(resolved / "backend" / "requirements.txt")
    pkg_name, frontend_pkgs = _parse_package_json(resolved / "frontend" / "package.json")

    vue_version = frontend_pkgs.get("@autum/stack-py-vue")
    if not vue_version:
        _, local_vue = _parse_package_json(resolved / "packages" / "autum-vue" / "package.json")
        if local_vue:
            vue_version = "workspace"

    project_name = env_vars.get("PROJECT_NAME") or pkg_name or resolved.name
    db_engine = env_vars.get("DB_ENGINE", "postgres").lower()
    raw_langs = env_vars.get("ENABLED_LANGUAGES", "en,pt-BR,es")
    languages = [lang.strip() for lang in raw_langs.split(",") if lang.strip()]

    return ProjectProfile(
        root=resolved,
        project_name=project_name,
        autum_framework_version=autum_version,
        python_version=platform.python_version(),
        db_engine=db_engine,
        languages=languages or ["en", "pt-BR", "es"],
        has_backend=(resolved / "backend").is_dir(),
        has_frontend=(resolved / "frontend").is_dir(),
        has_autum_wrapper=(resolved / "autum").is_file(),
        autum_vue_version=vue_version,
        backend_packages=backend_pkgs,
        frontend_packages=frontend_pkgs,
    )
