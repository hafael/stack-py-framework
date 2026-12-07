"""Versioned AI guidelines and Agent Skill templates for Autum Nitro."""

from typing import Dict

from .detector import ProjectProfile

NITRO_BEGIN_MARKER = "<!-- autum-nitro:start -->"
NITRO_END_MARKER = "<!-- autum-nitro:end -->"


def render_guidelines(profile: ProjectProfile) -> str:
    """Render tailored Autum Stack Py AI guidelines from *profile*."""
    cli_cmd = "python3 ./autum" if profile.has_autum_wrapper else "autum"
    langs = ", ".join(profile.languages)
    vue_ver = profile.autum_vue_version or "not detected"

    sections = [
        NITRO_BEGIN_MARKER,
        f"# Autum Stack Py — AI Guidelines ({profile.project_name})",
        "",
        "These guidelines are managed by **Autum Nitro** (`autum nitro:update`). "
        "Add project-specific conventions inside `.ai/rules/` so they are preserved across updates.",
        "",
        "## Detected Stack",
        f"- **autum-framework**: `{profile.autum_framework_version}`",
        f"- **@autum/stack-py-vue**: `{vue_ver}`",
        f"- **Python**: `{profile.python_version}`",
        f"- **Database Engine**: `{profile.db_engine}`",
        f"- **Enabled Languages**: `{langs}`",
        "",
        "## Core Architectural Conventions",
        "- Follow the predictable layered pipeline for every resource:",
        "  `Model -> Migration -> Schema -> Repository -> Service -> Router -> View -> Tests`",
        f"- Always prefer `{cli_cmd} make:module <ResourceName>` (or `--api-only`) before hand-rolling boilerplate.",
        "- Keep FastAPI routers thin: delegate business logic and ownership checks to **Services**, "
        "and database queries to **Repositories** extending `autum.repositories.BaseRepository`.",
        "- Never bypass Pydantic v2 request/response schemas or expose ORM models directly in responses.",
        "- Use `autum.create_app(...)` as the FastAPI application factory and `autum.database.Base` / "
        "`TimestampMixin` for SQLAlchemy 2.0 models.",
        "- Use `autum.auth.deps` (`get_current_user`, `get_current_active_superuser`, etc.) for protected routes.",
        "- Do not hardcode secrets, tokens, or `SECRET_KEY`; read configuration via `autum.get_settings()` / `.env`.",
        "",
        "## Frontend Conventions (@autum/stack-py-vue)",
        "- Use Vue 3 `<script setup lang=\"ts\">` with TypeScript strictness (`vue-tsc --noEmit`).",
        "- Reuse `@autum/stack-py-vue` primitives instead of duplicating components:",
        "  - UI: `BaseButton`, `BaseInput`, `BaseSelect`, `BaseDropdown`, `DeleteConfirmModal`, `ToastContainer`",
        "  - API & State: `createApiClient`, `createAuthStore`, `useThemeStore`",
        "  - Utilities: `createLogger`, `toastService`, `createAutumI18n`",
        "- Register new views in `frontend/src/router/index.ts` at `// [autum:routes]` and localize user-facing strings.",
        "",
        "## Essential Commands",
        f"- Scaffold full-stack CRUD module: `{cli_cmd} make:module <ResourceName>`",
        f"- Run migrations: `{cli_cmd} migrate` (create migration via Alembic `--autogenerate` first)",
        f"- Run test suites: `{cli_cmd} test` (or `make test`)",
        "- Static analysis & security: `make lint` and `make security-check`",
        "",
        "## Autum Nitro MCP Tools",
        "When the `autum-nitro` MCP server is connected, prefer inspecting live project state via tools:",
        "- `application-info`: stack versions, DB engine, and enabled languages.",
        "- `list-modules`: backend models/repositories/services/routers and frontend views.",
        "- `list-routes`: registered FastAPI endpoints and Vue Router routes.",
        "- `database-schema`: SQLAlchemy tables/columns and Alembic migration revisions.",
        "- `read-logs`: recent application logs with automatic secret redaction.",
        "- `search-docs`: search project documentation in `docs/` and framework guides.",
        NITRO_END_MARKER,
    ]
    return "\n".join(sections) + "\n"


def render_cursor_mdc(profile: ProjectProfile) -> str:
    """Render Cursor `.mdc` rule file wrapping Autum Nitro guidelines."""
    frontmatter = "\n".join(
        [
            "---",
            f"description: Autum Stack Py architectural guidelines and best practices for {profile.project_name}",
            "alwaysApply: true",
            "---",
            "",
        ]
    )
    return frontmatter + render_guidelines(profile)


def render_skills(profile: ProjectProfile) -> Dict[str, str]:
    """Return on-demand Agent Skill definitions keyed by skill directory name."""
    cli_cmd = "python3 ./autum" if profile.has_autum_wrapper else "autum"

    return {
        "autum-fullstack-module": _skill_fullstack_module(cli_cmd),
        "autum-backend-api": _skill_backend_api(cli_cmd),
        "autum-frontend-vue": _skill_frontend_vue(),
        "autum-testing-and-qa": _skill_testing_and_qa(cli_cmd),
    }


def _skill_fullstack_module(cli_cmd: str) -> str:
    return f"""---
name: autum-fullstack-module
description: Scaffold and customize full-stack CRUD modules in Autum Stack Py following the Model -> Migration -> Schema -> Repository -> Service -> Router -> View -> Tests pipeline.
---

# Autum Full-Stack Module Workflow

Use this skill whenever creating a new domain resource or full-stack CRUD feature.

## Steps

1. **Scaffold the module**
   - Run `{cli_cmd} make:module <ResourceName>` (singular PascalCase, e.g. `Note`, `InvoiceItem`), or add `--api-only` if no Vue view is needed.
   - This generates:
     - `backend/app/models_<slug>.py`
     - `backend/app/schemas_<slug>.py`
     - `backend/app/repositories/<slug>_repository.py`
     - `backend/app/services/<slug>_service.py`
     - `backend/app/routers/<slug>.py`
     - `backend/app/tests/test_<slug>.py`
     - `frontend/src/views/<Plural>View.vue` (unless `--api-only`)
   - It also auto-registers the router in `backend/app/main.py` (`# [autum:routers]`) and the route in `frontend/src/router/index.ts` (`// [autum:routes]`).

2. **Customize Model & Schemas**
   - Add SQLAlchemy 2.0 `Mapped[...]` columns and `mapped_column(...)` constraints to the model (inherit `Base` and `TimestampMixin` as appropriate).
   - Mirror create/update/response fields in Pydantic v2 schemas (`schemas_<slug>.py`).

3. **Create & Apply Migration**
   - Generate an Alembic migration (`alembic revision --autogenerate -m "add <slug> table"`).
   - Apply with `{cli_cmd} migrate` (or `{cli_cmd} migrate --local` outside Docker).

4. **Implement Service & View**
   - Enforce ownership/authorization and domain rules in `services/<slug>_service.py`.
   - Use `@autum/stack-py-vue` UI components (`BaseButton`, `BaseInput`, `BaseSelect`, `DeleteConfirmModal`) and `toastService` in the Vue view.

5. **Verify**
   - Update `backend/app/tests/test_<slug>.py` for custom fields and edge cases.
   - Run `{cli_cmd} test` and `make lint`.
"""


def _skill_backend_api(cli_cmd: str) -> str:
    return f"""---
name: autum-backend-api
description: Build FastAPI endpoints, SQLAlchemy 2.0 repositories, services, auth dependencies, i18n, and Alembic migrations in Autum Stack Py.
---

# Autum Backend API Conventions

Use this skill when working on `backend/app/` or `autum-framework` API layers.

## Architecture Rules

- **Models (`autum.database.Base`, `TimestampMixin`)**: Use SQLAlchemy 2.0 typed `Mapped` columns. Keep relationships explicit and avoid lazy-loading surprises in async/detached contexts.
- **Repositories (`autum.repositories.BaseRepository`)**: Encapsulate all SQLAlchemy queries in repository classes. Never put raw `db.query(...)` or `select(...)` calls inside FastAPI routers.
- **Services**: Hold business logic, ownership checks, and cross-repository orchestration. Raise explicit HTTP/domain errors rather than returning `None` silently.
- **Routers**: Validate input with Pydantic v2 schemas, declare `response_model=...`, enforce pagination bounds (`le=100`), and inject auth via `autum.auth.deps` (`get_current_user`, `get_current_active_superuser`).
- **Config & Secrets**: Access settings via `autum.get_settings()`. Never hardcode secrets or bypass `AutumSettings.validate_security()`.
- **Migrations**: Any model change requires an Alembic revision and `{cli_cmd} migrate`.
"""


def _skill_frontend_vue() -> str:
    return """---
name: autum-frontend-vue
description: Build Vue 3 TypeScript views, Pinia stores, API integrations, and i18n in Autum Stack Py using @autum/stack-py-vue.
---

# Autum Frontend Vue 3 Conventions

Use this skill when building or updating `frontend/src/` components, views, stores, or routes.

## Standards

- **Component Style**: Use `<script setup lang="ts">` with typed props/emits.
- **Shared Package (`@autum/stack-py-vue`)**:
  - Import UI primitives: `BaseButton`, `BaseInput`, `BaseSelect`, `BaseDropdown`, `DeleteConfirmModal`, `ToastContainer`.
  - Use `createApiClient` for authenticated Axios requests and `createAuthStore` / `useThemeStore` for auth and theme state.
  - Use `toastService` for user notifications and `createLogger` for structured client logging.
  - Use `createAutumI18n` / `useI18n` and add translation keys to `frontend/src/locales/` instead of hardcoding UI copy.
- **Routing**: Register protected or public routes in `frontend/src/router/index.ts` (preserving `// [autum:routes]`).
- **Verification**: Run `npm --prefix frontend run typecheck` (or `npx vue-tsc --noEmit`), `npm --prefix frontend test -- --run`, and `npm --prefix frontend run build`.
"""


def _skill_testing_and_qa(cli_cmd: str) -> str:
    return f"""---
name: autum-testing-and-qa
description: Write and run Pytest, Vitest, Ruff, Mypy, vue-tsc, Bandit, pip-audit, and npm audit checks for Autum Stack Py.
---

# Autum Testing & Quality Assurance

Use this skill when adding tests, fixing CI failures, or auditing security and code quality.

## Test Suites

- **Backend (Pytest)**:
  - Place tests in `backend/app/tests/test_<feature>.py`.
  - Test both happy paths and authorization/validation failures (`401`, `403`, `404`, `422`).
  - Run with `{cli_cmd} test --backend-only` or `pytest app/tests -v` inside `backend/`.
- **Frontend (Vitest + `@vue/test-utils`)**:
  - Place unit/component tests in `frontend/src/tests/`.
  - Run with `{cli_cmd} test --frontend-only --local` or `npm --prefix frontend test -- --run`.

## Linters, Typecheck & Security

- `make lint` — runs `mypy -p app` on backend and typechecking on `@autum/stack-py-vue` / frontend.
- `ruff check .` — lints Python code in `backend/`.
- `make security-check` — runs `bandit`, `pip-audit`, and `npm audit --audit-level=high`.
"""
