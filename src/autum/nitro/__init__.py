"""Autum Nitro — AI-assisted development toolkit (guidelines, skills, and MCP server)."""

from .detector import ProjectProfile, detect_project
from .installer import install_nitro, update_nitro
from .mcp_server import NitroMCPServer, run_mcp_server

__all__ = [
    "ProjectProfile",
    "NitroMCPServer",
    "detect_project",
    "install_nitro",
    "update_nitro",
    "run_mcp_server",
]
