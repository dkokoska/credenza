#!/usr/bin/env python3
"""Stdio MCP entrypoint for Metis Mnemosyne Engine."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core.metis_mcp import mcp  # noqa: E402

if __name__ == "__main__":
    mcp.run(transport="stdio")
