"""Stdio MCP (Model Context Protocol) server for Autum Nitro."""

import ast
import json
from pathlib import Path
import re
import sys
from typing import Any, Callable, Dict, List, Optional, TextIO

from .detector import detect_project

MCP_PROTOCOL_VERSION = "2024-11-05"

_SECRET_PATTERN = re.compile(
    r"(?i)(?:authorization\s*[:=]\s*(?:bearer|basic)\s+[^\s,;\"']+|"
    r"bearer\s+[A-Za-z0-9._-]+|"
    r"(?:secret_key|password|api_key|token)\s*[:=]\s*[^\s,;\"']+)"
)


def _redact_secrets(text: str) -> str:
    return _SECRET_PATTERN.sub("[REDACTED]", text)


class NitroMCPServer:
    """Zero-dependency JSON-RPC 2.0 stdio MCP server for Autum Stack Py projects."""

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self._tools: Dict[str, Dict[str, Any]] = {
            "application-info": {
                "description": "Inspect Autum Stack Py versions, database engine, languages, and dependencies.",
                "inputSchema": {"type": "object", "properties": {}},
                "handler": self._tool_application_info,
            },
            "list-modules": {
                "description": "List backend models, schemas, repositories, services, routers, tests, and frontend views.",
                "inputSchema": {"type": "object", "properties": {}},
                "handler": self._tool_list_modules,
            },
            "list-routes": {
                "description": "List FastAPI endpoints in backend/app/routers and Vue Router routes in frontend/src/router.",
                "inputSchema": {"type": "object", "properties": {}},
                "handler": self._tool_list_routes,
            },
            "database-schema": {
                "description": "Inspect SQLAlchemy models, table names, columns, and Alembic migration revisions.",
                "inputSchema": {"type": "object", "properties": {}},
                "handler": self._tool_database_schema,
            },
            "read-logs": {
                "description": "Read recent lines from application log files in logs/ with secret redaction.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "file": {"type": "string", "description": "Optional log filename inside logs/"},
                        "lines": {"type": "integer", "description": "Number of trailing lines (default 50, max 200)"},
                    },
                },
                "handler": self._tool_read_logs,
            },
            "search-docs": {
                "description": "Search project documentation (docs/, README*.md, UPGRADE.md, .ai/rules/) for a keyword.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "query": {"type": "string", "description": "Search term or phrase"},
                    },
                    "required": ["query"],
                },
                "handler": self._tool_search_docs,
            },
        }

    def handle_request(self, request: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Process a single JSON-RPC 2.0 request and return a response dict (or None for notifications)."""
        req_id = request.get("id")
        method = request.get("method", "")
        params = request.get("params") or {}

        if method == "notifications/initialized" or req_id is None:
            return None

        if method == "initialize":
            return self._ok(
                req_id,
                {
                    "protocolVersion": MCP_PROTOCOL_VERSION,
                    "capabilities": {"tools": {}},
                    "serverInfo": {
                        "name": "autum-nitro",
                        "version": detect_project(self.root).autum_framework_version,
                    },
                },
            )

        if method == "ping":
            return self._ok(req_id, {})

        if method == "tools/list":
            tools_payload = [
                {
                    "name": name,
                    "description": spec["description"],
                    "inputSchema": spec["inputSchema"],
                }
                for name, spec in self._tools.items()
            ]
            return self._ok(req_id, {"tools": tools_payload})

        if method == "tools/call":
            tool_name = params.get("name", "")
            arguments = params.get("arguments") or {}
            if tool_name not in self._tools:
                return self._error(req_id, -32602, f"Unknown tool: {tool_name}")
            handler: Callable[[Dict[str, Any]], Any] = self._tools[tool_name]["handler"]
            try:
                result = handler(arguments)
            except Exception as exc:  # pragma: no cover - defensive boundary
                return self._ok(
                    req_id,
                    {
                        "content": [{"type": "text", "text": f"Tool error: {exc}"}],
                        "isError": True,
                    },
                )
            text = result if isinstance(result, str) else json.dumps(result, indent=2, ensure_ascii=False)
            return self._ok(req_id, {"content": [{"type": "text", "text": text}]})

        return self._error(req_id, -32601, f"Method not found: {method}")

    @staticmethod
    def _ok(req_id: Any, result: Dict[str, Any]) -> Dict[str, Any]:
        return {"jsonrpc": "2.0", "id": req_id, "result": result}

    @staticmethod
    def _error(req_id: Any, code: int, message: str) -> Dict[str, Any]:
        return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}

    def _tool_application_info(self, _args: Dict[str, Any]) -> Dict[str, Any]:
        return detect_project(self.root).to_dict()

    def _tool_list_modules(self, _args: Dict[str, Any]) -> Dict[str, Any]:
        app_dir = self.root / "backend" / "app"
        views_dir = self.root / "frontend" / "src" / "views"

        def _rel_list(paths: List[Path]) -> List[str]:
            return sorted(str(p.relative_to(self.root)) for p in paths if p.is_file() and p.name != "__init__.py")

        return {
            "backend": {
                "models": _rel_list(list(app_dir.glob("models*.py"))) if app_dir.is_dir() else [],
                "schemas": _rel_list(list(app_dir.glob("schemas*.py"))) if app_dir.is_dir() else [],
                "repositories": _rel_list(list((app_dir / "repositories").glob("*.py")))
                if (app_dir / "repositories").is_dir()
                else [],
                "services": _rel_list(list((app_dir / "services").glob("*.py")))
                if (app_dir / "services").is_dir()
                else [],
                "routers": _rel_list(list((app_dir / "routers").glob("*.py")))
                if (app_dir / "routers").is_dir()
                else [],
                "tests": _rel_list(list((app_dir / "tests").glob("test_*.py")))
                if (app_dir / "tests").is_dir()
                else [],
            },
            "frontend": {
                "views": _rel_list(list(views_dir.rglob("*.vue"))) if views_dir.is_dir() else [],
            },
        }

    def _tool_list_routes(self, _args: Dict[str, Any]) -> Dict[str, Any]:
        routers_dir = self.root / "backend" / "app" / "routers"
        backend_routes: List[Dict[str, str]] = []
        if routers_dir.is_dir():
            for router_file in sorted(routers_dir.glob("*.py")):
                if router_file.name == "__init__.py":
                    continue
                backend_routes.extend(self._extract_fastapi_routes(router_file))

        vue_routes: List[Dict[str, str]] = []
        router_ts = self.root / "frontend" / "src" / "router" / "index.ts"
        if router_ts.is_file():
            content = router_ts.read_text(encoding="utf-8")
            for match in re.finditer(
                r"path:\s*['\"]([^'\"]+)['\"](?:[^}]*?name:\s*['\"]([^'\"]+)['\"])?",
                content,
                re.DOTALL,
            ):
                vue_routes.append({"path": match.group(1), "name": match.group(2) or ""})

        return {"backend_routes": backend_routes, "frontend_routes": vue_routes}

    def _extract_fastapi_routes(self, router_file: Path) -> List[Dict[str, str]]:
        routes: List[Dict[str, str]] = []
        try:
            source = router_file.read_text(encoding="utf-8")
            tree = ast.parse(source)
        except (OSError, SyntaxError):
            return routes

        prefix = ""
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
                func = node.value.func
                if isinstance(func, ast.Name) and func.id == "APIRouter":
                    for kw in node.value.keywords:
                        if kw.arg == "prefix" and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
                            prefix = kw.value.value

        http_methods = {"get", "post", "put", "patch", "delete", "options", "head"}
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for dec in node.decorator_list:
                if isinstance(dec, ast.Call) and isinstance(dec.func, ast.Attribute):
                    if dec.func.attr in http_methods and dec.args:
                        first_arg = dec.args[0]
                        sub_path = first_arg.value if isinstance(first_arg, ast.Constant) and isinstance(first_arg.value, str) else ""
                        routes.append(
                            {
                                "method": dec.func.attr.upper(),
                                "path": f"{prefix}{sub_path}" or "/",
                                "handler": node.name,
                                "file": str(router_file.relative_to(self.root)),
                            }
                        )
        return routes

    def _tool_database_schema(self, _args: Dict[str, Any]) -> Dict[str, Any]:
        app_dir = self.root / "backend" / "app"
        models: List[Dict[str, Any]] = []
        if app_dir.is_dir():
            for model_file in sorted(app_dir.glob("models*.py")):
                models.extend(self._extract_sqlalchemy_models(model_file))

        versions_dir = self.root / "backend" / "alembic" / "versions"
        migrations = (
            sorted(p.name for p in versions_dir.glob("*.py") if p.name != "__init__.py")
            if versions_dir.is_dir()
            else []
        )
        return {"models": models, "alembic_revisions": migrations}

    def _extract_sqlalchemy_models(self, model_file: Path) -> List[Dict[str, Any]]:
        found: List[Dict[str, Any]] = []
        try:
            tree = ast.parse(model_file.read_text(encoding="utf-8"))
        except (OSError, SyntaxError):
            return found

        for node in tree.body:
            if not isinstance(node, ast.ClassDef):
                continue
            tablename: Optional[str] = None
            columns: List[str] = []
            for stmt in node.body:
                if isinstance(stmt, ast.Assign):
                    for target in stmt.targets:
                        if isinstance(target, ast.Name) and target.id == "__tablename__":
                            if isinstance(stmt.value, ast.Constant) and isinstance(stmt.value.value, str):
                                tablename = stmt.value.value
                        elif isinstance(target, ast.Name) and not target.id.startswith("_"):
                            columns.append(target.id)
                elif isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
                    if not stmt.target.id.startswith("_"):
                        columns.append(stmt.target.id)
            if tablename or columns:
                found.append(
                    {
                        "class": node.name,
                        "table": tablename,
                        "columns": columns,
                        "file": str(model_file.relative_to(self.root)),
                    }
                )
        return found

    def _tool_read_logs(self, args: Dict[str, Any]) -> Dict[str, Any]:
        logs_dir = self.root / "logs"
        if not logs_dir.is_dir():
            return {"files": [], "lines": []}

        limit = min(max(int(args.get("lines", 50)), 1), 200)
        requested = args.get("file")
        log_files = sorted(p for p in logs_dir.iterdir() if p.is_file())
        if not log_files:
            return {"files": [], "lines": []}

        target = logs_dir / requested if requested else log_files[-1]
        if not target.is_file() or target.resolve().parent != logs_dir.resolve():
            return {"files": [p.name for p in log_files], "lines": []}

        raw_lines = target.read_text(encoding="utf-8", errors="replace").splitlines()
        tail = [_redact_secrets(line) for line in raw_lines[-limit:]]
        return {"file": target.name, "files": [p.name for p in log_files], "lines": tail}

    def _tool_search_docs(self, args: Dict[str, Any]) -> Dict[str, Any]:
        query = str(args.get("query", "")).strip()
        if not query:
            return {"matches": []}

        candidates: List[Path] = []
        for pattern in ("README*.md", "UPGRADE.md", "CHANGELOG.md", "docs/*.md", ".ai/rules/*.md"):
            candidates.extend(sorted(self.root.glob(pattern)))

        needle = query.lower()
        matches: List[Dict[str, Any]] = []
        for path in candidates:
            if not path.is_file():
                continue
            for idx, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), start=1):
                if needle in line.lower():
                    matches.append(
                        {
                            "file": str(path.relative_to(self.root)),
                            "line": idx,
                            "snippet": line.strip()[:200],
                        }
                    )
                    if len(matches) >= 25:
                        return {"matches": matches}
        return {"matches": matches}


def run_mcp_server(
    root: Path,
    stdin: Optional[TextIO] = None,
    stdout: Optional[TextIO] = None,
) -> int:
    """Run the Nitro stdio MCP loop until EOF."""
    in_stream = stdin or sys.stdin
    out_stream = stdout or sys.stdout
    server = NitroMCPServer(root=root)

    for raw_line in in_stream:
        line = raw_line.strip()
        if not line:
            continue
        try:
            request = json.loads(line)
        except json.JSONDecodeError:
            err = server._error(None, -32700, "Parse error")
            out_stream.write(json.dumps(err) + "\n")
            out_stream.flush()
            continue

        response = server.handle_request(request)
        if response is not None:
            out_stream.write(json.dumps(response, ensure_ascii=False) + "\n")
            out_stream.flush()

    return 0
