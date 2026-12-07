import io
import json
from pathlib import Path

from autum.cli.main import main
from autum.nitro import NitroMCPServer, detect_project, run_mcp_server


def _scaffold_sample_project(root: Path) -> Path:
    assert main(["--root", str(root), "new", "Nitro Sample", "--db", "postgres"]) == 0
    project_root = root / "nitro-sample"
    assert main(["--root", str(project_root), "make:module", "Note"]) == 0
    return project_root


def test_detect_project_reads_stack_metadata(tmp_path: Path):
    project_root = _scaffold_sample_project(tmp_path)
    profile = detect_project(project_root)

    assert profile.has_backend is True
    assert profile.has_frontend is True
    assert profile.has_autum_wrapper is False
    assert profile.db_engine == "postgres"
    assert profile.autum_vue_version is not None
    assert "autum-framework" in profile.backend_packages


def test_nitro_install_and_idempotent_update(tmp_path: Path):
    project_root = _scaffold_sample_project(tmp_path)

    assert main(["--root", str(project_root), "nitro:install"]) == 0

    agents_md = project_root / "AGENTS.md"
    claude_md = project_root / "CLAUDE.md"
    cursor_mdc = project_root / ".cursor" / "rules" / "autum-stack-py.mdc"
    copilot_md = project_root / ".github" / "copilot-instructions.md"
    mcp_json = project_root / ".mcp.json"
    cursor_mcp = project_root / ".cursor" / "mcp.json"
    custom_rule = project_root / ".ai" / "rules" / "team.md"

    for expected in (agents_md, claude_md, cursor_mdc, copilot_md, mcp_json, cursor_mcp):
        assert expected.exists()

    assert (project_root / ".agents" / "skills" / "autum-fullstack-module" / "SKILL.md").exists()
    assert (project_root / ".agents" / "skills" / "autum-backend-api" / "SKILL.md").exists()
    assert (project_root / ".agents" / "skills" / "autum-frontend-vue" / "SKILL.md").exists()
    assert (project_root / ".agents" / "skills" / "autum-testing-and-qa" / "SKILL.md").exists()

    # Add custom user content outside Nitro markers and a second MCP server
    agents_md.write_text("# Team Header\n\n" + agents_md.read_text(encoding="utf-8"), encoding="utf-8")
    custom_rule.write_text("# Never use raw SQL\n", encoding="utf-8")
    mcp_data = json.loads(mcp_json.read_text(encoding="utf-8"))
    mcp_data["mcpServers"]["other-server"] = {"command": "echo", "args": ["ok"]}
    mcp_json.write_text(json.dumps(mcp_data), encoding="utf-8")

    assert main(["--root", str(project_root), "nitro:update"]) == 0

    assert agents_md.read_text(encoding="utf-8").startswith("# Team Header")
    assert custom_rule.read_text(encoding="utf-8") == "# Never use raw SQL\n"
    updated_mcp = json.loads(mcp_json.read_text(encoding="utf-8"))
    assert "other-server" in updated_mcp["mcpServers"]
    assert updated_mcp["mcpServers"]["autum-nitro"] == {
        "command": "autum",
        "args": ["nitro:mcp"],
    }


def test_nitro_install_selective_agents(tmp_path: Path):
    project_root = _scaffold_sample_project(tmp_path)
    assert main(["--root", str(project_root), "nitro:install", "--agents", "cursor", "--no-skills"]) == 0

    assert (project_root / ".cursor" / "rules" / "autum-stack-py.mdc").exists()
    assert (project_root / ".cursor" / "mcp.json").exists()
    assert not (project_root / "AGENTS.md").exists()
    assert not (project_root / "CLAUDE.md").exists()
    assert not (project_root / ".agents" / "skills").exists()


def test_nitro_mcp_server_tools_and_stdio_loop(tmp_path: Path):
    project_root = _scaffold_sample_project(tmp_path)
    logs_dir = project_root / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    (logs_dir / "app.log").write_text(
        "INFO startup complete\nERROR auth failed Authorization: Bearer super-secret-jwt\n",
        encoding="utf-8",
    )
    (project_root / "README.md").write_text("# Nitro Sample\nBuilt with Autum Stack Py\n", encoding="utf-8")

    server = NitroMCPServer(project_root)

    init_resp = server.handle_request({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
    assert init_resp is not None
    assert init_resp["result"]["serverInfo"]["name"] == "autum-nitro"

    list_resp = server.handle_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    assert list_resp is not None
    tool_names = {t["name"] for t in list_resp["result"]["tools"]}
    assert {
        "application-info",
        "list-modules",
        "list-routes",
        "database-schema",
        "read-logs",
        "search-docs",
    }.issubset(tool_names)

    modules_resp = server.handle_request(
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "list-modules"}}
    )
    modules_payload = json.loads(modules_resp["result"]["content"][0]["text"])
    assert "backend/app/models_note.py" in modules_payload["backend"]["models"]
    assert "frontend/src/views/NotesView.vue" in modules_payload["frontend"]["views"]

    routes_resp = server.handle_request(
        {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "list-routes"}}
    )
    routes_payload = json.loads(routes_resp["result"]["content"][0]["text"])
    assert any("/notes" in r["path"] for r in routes_payload["backend_routes"])
    assert any(r["path"] == "/notes" for r in routes_payload["frontend_routes"])

    schema_resp = server.handle_request(
        {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "database-schema"}}
    )
    schema_payload = json.loads(schema_resp["result"]["content"][0]["text"])
    assert any(m["class"] == "Note" for m in schema_payload["models"])

    logs_resp = server.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 6,
            "method": "tools/call",
            "params": {"name": "read-logs", "arguments": {"lines": 10}},
        }
    )
    logs_text = logs_resp["result"]["content"][0]["text"]
    assert "super-secret-jwt" not in logs_text
    assert "[REDACTED]" in logs_text

    docs_resp = server.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 7,
            "method": "tools/call",
            "params": {"name": "search-docs", "arguments": {"query": "Autum Stack Py"}},
        }
    )
    docs_payload = json.loads(docs_resp["result"]["content"][0]["text"])
    assert any(m["file"] == "README.md" for m in docs_payload["matches"])

    # Stdio transport round-trip
    stdin = io.StringIO(
        json.dumps({"jsonrpc": "2.0", "id": 10, "method": "ping"}) + "\n"
        + json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n"
    )
    stdout = io.StringIO()
    assert run_mcp_server(project_root, stdin=stdin, stdout=stdout) == 0
    lines = stdout.getvalue().strip().splitlines()
    assert len(lines) == 1
    assert json.loads(lines[0]) == {"jsonrpc": "2.0", "id": 10, "result": {}}
