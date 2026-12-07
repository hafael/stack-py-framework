"""Installer and updater for Autum Nitro guidelines, skills, and MCP configs."""

import json
from pathlib import Path
import re
from typing import Iterable, List, Optional

from .detector import ProjectProfile, detect_project
from .templates import (
    NITRO_BEGIN_MARKER,
    NITRO_END_MARKER,
    render_cursor_mdc,
    render_guidelines,
    render_skills,
)

SUPPORTED_AGENTS = ("agents", "claude", "cursor", "copilot")


def _upsert_managed_block(path: Path, block: str) -> None:
    """Insert or replace the Nitro-managed block while preserving user content."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_text(block, encoding="utf-8")
        return

    existing = path.read_text(encoding="utf-8")
    pattern = re.compile(
        re.escape(NITRO_BEGIN_MARKER) + r".*?" + re.escape(NITRO_END_MARKER) + r"\n?",
        re.DOTALL,
    )
    if pattern.search(existing):
        updated = pattern.sub(block, existing, count=1)
    else:
        separator = "\n" if existing.endswith("\n") else "\n\n"
        updated = existing + separator + block if existing.strip() else block
    path.write_text(updated, encoding="utf-8")


def _upsert_mcp_config(path: Path, profile: ProjectProfile) -> None:
    """Register or update the `autum-nitro` MCP server entry in a JSON config."""
    path.parent.mkdir(parents=True, exist_ok=True)
    data: dict = {}
    if path.exists():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                data = loaded
        except (OSError, json.JSONDecodeError):
            data = {}

    servers = data.get("mcpServers")
    if not isinstance(servers, dict):
        servers = {}

    if profile.has_autum_wrapper:
        entry = {"command": "python3", "args": ["./autum", "nitro:mcp"]}
    else:
        entry = {"command": "autum", "args": ["nitro:mcp"]}

    servers["autum-nitro"] = entry
    data["mcpServers"] = servers
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _ensure_ai_rules_dir(root: Path) -> Optional[Path]:
    """Create `.ai/rules/README.md` if missing so teams have a preserved rules directory."""
    readme = root / ".ai" / "rules" / "README.md"
    if readme.exists():
        return None
    readme.parent.mkdir(parents=True, exist_ok=True)
    readme.write_text(
        "# Project AI Rules\n\n"
        "Place project-specific Markdown rules in this directory (`.ai/rules/*.md`).\n"
        "`autum nitro:update` never overwrites files in `.ai/rules/`.\n",
        encoding="utf-8",
    )
    return readme


def _install_skills(root: Path, profile: ProjectProfile) -> List[Path]:
    written: List[Path] = []
    for skill_name, content in render_skills(profile).items():
        skill_file = root / ".agents" / "skills" / skill_name / "SKILL.md"
        skill_file.parent.mkdir(parents=True, exist_ok=True)
        skill_file.write_text(content, encoding="utf-8")
        written.append(skill_file)
    return written


def normalize_agents(agents: Optional[Iterable[str]]) -> List[str]:
    """Validate and normalize target agent identifiers."""
    if not agents:
        return list(SUPPORTED_AGENTS)
    normalized: List[str] = []
    for item in agents:
        key = item.strip().lower()
        if key == "all":
            return list(SUPPORTED_AGENTS)
        if key not in SUPPORTED_AGENTS:
            raise ValueError(
                f"Unsupported agent '{item}'. Choose from: {', '.join(SUPPORTED_AGENTS)}, all."
            )
        if key not in normalized:
            normalized.append(key)
    return normalized


def install_nitro(
    root: Path,
    agents: Optional[Iterable[str]] = None,
    with_mcp: bool = True,
    with_skills: bool = True,
) -> List[Path]:
    """Install Autum Nitro guidelines, skills, and MCP configuration into *root*."""
    resolved = root.resolve()
    profile = detect_project(resolved)
    targets = normalize_agents(agents)
    written: List[Path] = []

    guidelines = render_guidelines(profile)

    if "agents" in targets:
        agents_md = resolved / "AGENTS.md"
        _upsert_managed_block(agents_md, guidelines)
        written.append(agents_md)
        if with_mcp:
            mcp_json = resolved / ".mcp.json"
            _upsert_mcp_config(mcp_json, profile)
            written.append(mcp_json)

    if "claude" in targets:
        claude_md = resolved / "CLAUDE.md"
        _upsert_managed_block(claude_md, guidelines)
        written.append(claude_md)
        if with_mcp and (resolved / ".mcp.json") not in written:
            mcp_json = resolved / ".mcp.json"
            _upsert_mcp_config(mcp_json, profile)
            written.append(mcp_json)

    if "cursor" in targets:
        cursor_rule = resolved / ".cursor" / "rules" / "autum-stack-py.mdc"
        cursor_rule.parent.mkdir(parents=True, exist_ok=True)
        cursor_rule.write_text(render_cursor_mdc(profile), encoding="utf-8")
        written.append(cursor_rule)
        if with_mcp:
            cursor_mcp = resolved / ".cursor" / "mcp.json"
            _upsert_mcp_config(cursor_mcp, profile)
            written.append(cursor_mcp)

    if "copilot" in targets:
        copilot_md = resolved / ".github" / "copilot-instructions.md"
        _upsert_managed_block(copilot_md, guidelines)
        written.append(copilot_md)

    if with_skills:
        written.extend(_install_skills(resolved, profile))

    rules_readme = _ensure_ai_rules_dir(resolved)
    if rules_readme is not None:
        written.append(rules_readme)

    return written


def update_nitro(root: Path) -> List[Path]:
    """Refresh previously installed Nitro guidelines, skills, and MCP configs."""
    resolved = root.resolve()
    profile = detect_project(resolved)
    guidelines = render_guidelines(profile)
    updated: List[Path] = []

    for rel in ("AGENTS.md", "CLAUDE.md", ".github/copilot-instructions.md"):
        target = resolved / rel
        if target.exists():
            _upsert_managed_block(target, guidelines)
            updated.append(target)

    cursor_rule = resolved / ".cursor" / "rules" / "autum-stack-py.mdc"
    if cursor_rule.exists():
        cursor_rule.write_text(render_cursor_mdc(profile), encoding="utf-8")
        updated.append(cursor_rule)

    for rel in (".mcp.json", ".cursor/mcp.json"):
        mcp_path = resolved / rel
        if mcp_path.exists():
            _upsert_mcp_config(mcp_path, profile)
            updated.append(mcp_path)

    if (resolved / ".agents" / "skills").exists():
        updated.extend(_install_skills(resolved, profile))

    return updated
