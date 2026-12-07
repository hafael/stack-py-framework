import argparse
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
from typing import List, Optional

from ..nitro import install_nitro, run_mcp_server, update_nitro
from .module_generator import generate_module
from .publish import PUBLISH_TAGS, publish_assets
from .scaffold import scaffold_new_project


def slugify(value: str) -> str:
    """Convert a display name into a lowercase slug suitable for package/repo names."""
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "-", value.strip().lower()).strip("-")
    return cleaned or "autum-app"


def snake_slug(value: str) -> str:
    """Convert a display name into a snake_case identifier for Docker/DB names."""
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "_", value.strip().lower()).strip("_")
    return cleaned or "autum_app"


def generate_secret_key() -> str:
    """Generate a cryptographically secure URL-safe secret key."""
    return secrets.token_urlsafe(48)


def ensure_env_file(root: Path) -> Path:
    """Ensure .env exists at root by copying .env-example if needed."""
    env_path = root / ".env"
    example_path = root / ".env-example"
    if not env_path.exists():
        if example_path.exists():
            shutil.copyfile(example_path, env_path)
        else:
            env_path.write_text("", encoding="utf-8")
    return env_path


def update_env_values(env_path: Path, updates: dict[str, str]) -> None:
    """Update or append key=value pairs in a .env file while preserving comments."""
    lines = env_path.read_text(encoding="utf-8").splitlines() if env_path.exists() else []
    remaining = dict(updates)
    new_lines: List[str] = []

    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in line:
            new_lines.append(line)
            continue
        key, _ = line.split("=", 1)
        key = key.strip()
        if key in remaining:
            val = remaining.pop(key)
            formatted = f'"{val}"' if " " in val and not val.startswith('"') else val
            new_lines.append(f"{key}={formatted}")
        else:
            new_lines.append(line)

    for key, val in remaining.items():
        formatted = f'"{val}"' if " " in val and not val.startswith('"') else val
        new_lines.append(f"{key}={formatted}")

    env_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")


def update_json_file(path: Path, updates: dict[str, str]) -> None:
    """Update top-level string keys in a JSON file if it exists."""
    if not path.exists():
        return
    data = json.loads(path.read_text(encoding="utf-8"))
    for key, value in updates.items():
        data[key] = value
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def cmd_key_generate(root: Path) -> int:
    env_path = ensure_env_file(root)
    new_key = generate_secret_key()
    update_env_values(env_path, {"SECRET_KEY": new_key})
    print(f"✔ SECRET_KEY generated and saved to {env_path}")
    return 0


def cmd_init(
    root: Path,
    name: Optional[str] = None,
    domain: Optional[str] = None,
    languages: Optional[str] = None,
    db: Optional[str] = None,
    non_interactive: bool = False,
) -> int:
    default_name = name or "My Autum App"
    default_domain = domain or "localhost"
    default_languages = languages or "en,pt-BR,es"
    default_db = (db or "postgres").lower()

    if not non_interactive:
        if name is None:
            entered = input(f"Project name [{default_name}]: ").strip()
            default_name = entered or default_name
        if domain is None:
            entered = input(f"Domain [{default_domain}]: ").strip()
            default_domain = entered or default_domain
        if languages is None:
            entered = input(f"Enabled languages [{default_languages}]: ").strip()
            default_languages = entered or default_languages
        if db is None:
            entered = (
                input(f"Database engine (postgres/mysql/mariadb) [{default_db}]: ")
                .strip()
                .lower()
            )
            default_db = entered or default_db

    if default_db not in {"postgres", "mysql", "mariadb"}:
        raise ValueError(
            f"Unsupported database engine '{default_db}'. Choose postgres, mysql, or mariadb."
        )

    proj_slug = slugify(default_name)
    proj_snake = snake_slug(default_name)
    secret_key = generate_secret_key()
    db_name = f"{proj_snake}_db"

    env_path = ensure_env_file(root)
    env_updates = {
        "PROJECT_NAME": proj_snake,
        "REPOSITORY": proj_slug,
        "DOMAIN": default_domain,
        "SECRET_KEY": secret_key,
        "DB_ENGINE": default_db,
        "VITE_PROJECT_NAME": default_name,
        "SUPPORTED_LANGUAGES": default_languages,
    }
    if default_db == "mysql":
        env_updates.update(
            {
                "COMPOSE_PROFILES": "mysql",
                "MYSQL_DATABASE": db_name,
                "MYSQL_USER": "admin",
                "MYSQL_PASSWORD": "secret",
                "MYSQL_ROOT_PASSWORD": "secret",
                "DATABASE_URL": f"mysql+pymysql://admin:secret@db:3306/{db_name}",
            }
        )
    elif default_db == "mariadb":
        env_updates.update(
            {
                "COMPOSE_PROFILES": "mariadb",
                "MARIADB_DATABASE": db_name,
                "MARIADB_USER": "admin",
                "MARIADB_PASSWORD": "secret",
                "MARIADB_ROOT_PASSWORD": "secret",
                "DATABASE_URL": f"mysql+pymysql://admin:secret@db:3306/{db_name}",
            }
        )
    else:
        env_updates.update(
            {
                "COMPOSE_PROFILES": "postgres",
                "POSTGRES_DB": db_name,
                "DATABASE_URL": f"postgresql://admin:secret@db:5432/{db_name}",
            }
        )
    if default_domain != "localhost":
        env_updates["FRONTEND_URL"] = f"https://{default_domain}"

    update_env_values(env_path, env_updates)

    short_name = default_name[:12].strip() or proj_slug[:12]
    update_json_file(
        root / "frontend" / "public" / "manifest.json",
        {
            "name": default_name,
            "short_name": short_name,
            "description": f"{default_name} — Powered by Autum Stack Py",
        },
    )
    update_json_file(
        root / "frontend" / "package.json",
        {"name": f"{proj_slug}-frontend"},
    )

    print(f"✔ Initialized '{default_name}' ({proj_slug})")
    print(f"✔ Updated {env_path}")
    print("✔ Next step: run 'make up' (or 'docker compose up --build -d')")
    return 0


def _run_cmd(cmd: List[str], cwd: Path, env: Optional[dict[str, str]] = None) -> int:
    print(f"$ {' '.join(cmd)}")
    merged_env = os.environ.copy()
    if env:
        merged_env.update(env)
    result = subprocess.run(cmd, cwd=str(cwd), env=merged_env)
    return result.returncode


def cmd_migrate(root: Path, local: bool = False) -> int:
    if local:
        return _run_cmd(["alembic", "upgrade", "head"], cwd=root / "backend")
    return _run_cmd(
        ["docker", "compose", "exec", "-T", "api", "alembic", "upgrade", "head"],
        cwd=root,
    )


def cmd_rollback(root: Path, steps: int = 1, local: bool = False) -> int:
    target = f"-{abs(steps)}"
    if local:
        return _run_cmd(["alembic", "downgrade", target], cwd=root / "backend")
    return _run_cmd(
        ["docker", "compose", "exec", "-T", "api", "alembic", "downgrade", target],
        cwd=root,
    )


def cmd_seed(root: Path, reset_passwords: bool = False, local: bool = False) -> int:
    script_cmd = ["python", "master_seed.py"]
    if reset_passwords:
        script_cmd.append("--reset-passwords")

    if local:
        return _run_cmd(script_cmd, cwd=root / "backend")
    return _run_cmd(
        ["docker", "compose", "exec", "-T", "api", *script_cmd],
        cwd=root,
    )


def cmd_test(
    root: Path,
    backend_only: bool = False,
    frontend_only: bool = False,
    local: bool = False,
) -> int:
    if not frontend_only:
        if local:
            rc = _run_cmd(
                [sys.executable, "-m", "pytest", "app/tests", "-v"],
                cwd=root / "backend",
                env={"PYTHONPATH": "."},
            )
        else:
            rc = _run_cmd(
                ["docker", "compose", "exec", "-T", "api", "pytest", "app/tests", "-v"],
                cwd=root,
            )
        if rc != 0:
            return rc

    if not backend_only:
        if local:
            rc = _run_cmd(["npm", "test", "--", "--run"], cwd=root / "frontend")
        else:
            rc = _run_cmd(
                ["docker", "compose", "exec", "-T", "frontend", "npm", "test", "--", "--run"],
                cwd=root,
            )
        if rc != 0:
            return rc

    return 0


def cmd_publish(root: Path, tag: str, force: bool = False) -> int:
    written, skipped = publish_assets(root, tag=tag, force=force)
    for path in written:
        print(f"✔ Published {path}")
    for path in skipped:
        print(f"• Skipped existing {path} (use --force to overwrite)")
    return 0


def cmd_new(
    root: Path,
    project: str,
    domain: str = "localhost",
    languages: str = "en,pt-BR,es",
    db: str = "postgres",
) -> int:
    proj_slug = slugify(project)
    target_dir = root / proj_slug
    created = scaffold_new_project(
        target_dir,
        project_name=project,
        proj_slug=proj_slug,
        db=db,
    )
    for path in created:
        print(f"✔ Created {path}")

    cmd_init(
        root=target_dir,
        name=project,
        domain=domain,
        languages=languages,
        db=db,
        non_interactive=True,
    )
    print(f"✔ Project '{project}' created at {target_dir}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="autum",
        description="Autum Stack Py CLI",
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=Path.cwd(),
        help="Project root directory (defaults to current working directory)",
    )

    subparsers = parser.add_subparsers(dest="command", required=True)

    # new
    new_p = subparsers.add_parser("new", help="Create a new Autum project skeleton")
    new_p.add_argument("project", help="Project name or directory slug")
    new_p.add_argument("--domain", default="localhost", help="Production domain")
    new_p.add_argument("--languages", default="en,pt-BR,es", help="Supported languages")
    new_p.add_argument(
        "--db",
        choices=["postgres", "mysql", "mariadb"],
        default="postgres",
        help="Database engine",
    )

    # init
    init_p = subparsers.add_parser("init", help="Initialize a project in the current directory")
    init_p.add_argument("--name", help="Project display name")
    init_p.add_argument("--domain", help="Production domain (e.g. app.example.com)")
    init_p.add_argument("--languages", help="Comma-separated supported languages (e.g. en,pt-BR,es)")
    init_p.add_argument(
        "--db",
        choices=["postgres", "mysql", "mariadb"],
        help="Database engine (postgres, mysql, or mariadb)",
    )
    init_p.add_argument("-y", "--yes", action="store_true", help="Run non-interactively with defaults/flags")

    # key:generate
    subparsers.add_parser("key:generate", help="Generate a new SECRET_KEY in .env")

    # migrate
    mig_p = subparsers.add_parser("migrate", help="Run pending Alembic database migrations")
    mig_p.add_argument("--local", action="store_true", help="Run locally instead of inside Docker")

    # rollback
    rb_p = subparsers.add_parser("rollback", help="Rollback Alembic database migrations")
    rb_p.add_argument("--steps", type=int, default=1, help="Number of migrations to rollback (default: 1)")
    rb_p.add_argument("--local", action="store_true", help="Run locally instead of inside Docker")

    # seed
    seed_p = subparsers.add_parser("seed", help="Run initial database seed (master_seed.py)")
    seed_p.add_argument("--reset-passwords", action="store_true", help="Reset existing admin passwords from .env")
    seed_p.add_argument("--local", action="store_true", help="Run locally instead of inside Docker")

    # test
    test_p = subparsers.add_parser("test", help="Run backend and frontend test suites")
    test_p.add_argument("--backend-only", action="store_true", help="Run only backend pytest suite")
    test_p.add_argument("--frontend-only", action="store_true", help="Run only frontend vitest suite")
    test_p.add_argument("--local", action="store_true", help="Run frontend tests locally instead of inside Docker")

    # make:module
    mod_p = subparsers.add_parser(
        "make:module",
        help="Scaffold a full-stack CRUD module (Model, Schema, Repository, Service, Router, View, Tests)",
    )
    mod_p.add_argument("name", help="Resource name in singular (e.g. Note, BlogPost)")
    mod_p.add_argument("--api-only", action="store_true", help="Generate only backend files")

    # publish
    pub_p = subparsers.add_parser(
        "publish",
        help="Publish framework assets (locales, emails, infra, config, migrations) for customization",
    )
    pub_p.add_argument(
        "--tag",
        required=True,
        choices=list(PUBLISH_TAGS),
        help="Asset group to publish",
    )
    pub_p.add_argument("--force", action="store_true", help="Overwrite existing files")

    # nitro:install
    ni_p = subparsers.add_parser(
        "nitro:install",
        help="Install Autum Nitro AI guidelines, Agent Skills, and MCP configuration",
    )
    ni_p.add_argument(
        "--agents",
        default="all",
        help="Comma-separated targets: agents,claude,cursor,copilot,all (default: all)",
    )
    ni_p.add_argument("--no-mcp", action="store_true", help="Skip generating MCP config files")
    ni_p.add_argument("--no-skills", action="store_true", help="Skip installing .agents/skills")

    # nitro:update
    subparsers.add_parser(
        "nitro:update",
        help="Refresh Autum Nitro guidelines, skills, and MCP configuration",
    )

    # nitro:mcp
    subparsers.add_parser(
        "nitro:mcp",
        help="Start the Autum Nitro MCP server over stdio",
    )

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    root: Path = args.root.resolve()

    if args.command == "new":
        return cmd_new(
            root=root,
            project=args.project,
            domain=args.domain,
            languages=args.languages,
            db=args.db,
        )
    if args.command == "init":
        return cmd_init(
            root=root,
            name=args.name,
            domain=args.domain,
            languages=args.languages,
            db=args.db,
            non_interactive=args.yes,
        )
    if args.command == "key:generate":
        return cmd_key_generate(root=root)
    if args.command == "migrate":
        return cmd_migrate(root=root, local=args.local)
    if args.command == "rollback":
        return cmd_rollback(root=root, steps=args.steps, local=args.local)
    if args.command == "seed":
        return cmd_seed(root=root, reset_passwords=args.reset_passwords, local=args.local)
    if args.command == "test":
        return cmd_test(
            root=root,
            backend_only=args.backend_only,
            frontend_only=args.frontend_only,
            local=args.local,
        )
    if args.command == "make:module":
        created = generate_module(root=root, raw_name=args.name, api_only=args.api_only)
        for file_path in created:
            print(f"✔ Created {file_path}")
        print("✔ Registered router in backend/app/main.py")
        if not args.api_only:
            print("✔ Registered route in frontend/src/router/index.ts")
        print("ℹ Next step: run 'alembic revision --autogenerate' and 'autum migrate' to create the DB table.")
        return 0
    if args.command == "publish":
        return cmd_publish(root=root, tag=args.tag, force=args.force)
    if args.command == "nitro:install":
        agent_list = [a.strip() for a in args.agents.split(",") if a.strip()]
        written = install_nitro(
            root=root,
            agents=agent_list,
            with_mcp=not args.no_mcp,
            with_skills=not args.no_skills,
        )
        for file_path in written:
            print(f"✔ Nitro wrote {file_path}")
        return 0
    if args.command == "nitro:update":
        updated = update_nitro(root=root)
        if not updated:
            print("ℹ No existing Autum Nitro files found. Run 'autum nitro:install' first.")
            return 0
        for file_path in updated:
            print(f"✔ Nitro updated {file_path}")
        return 0
    if args.command == "nitro:mcp":
        return run_mcp_server(root=root)

    parser.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
