"""Shared helpers for locating FFmpeg binaries and resolving project paths."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

STUDIO_ROOT = Path(__file__).resolve().parent.parent


def find_binary(name: str) -> str:
    """Find an executable on PATH or inside Windows WinGet install directories."""
    found = shutil.which(name)
    if found:
        return found

    exe = f"{name}.exe" if os.name == "nt" and not name.endswith(".exe") else name
    local_app = Path(os.environ.get("LOCALAPPDATA", ""))
    winget_links = local_app / "Microsoft" / "WinGet" / "Links" / exe
    if winget_links.exists():
        return str(winget_links)

    packages_dir = local_app / "Microsoft" / "WinGet" / "Packages"
    if packages_dir.exists():
        for match in packages_dir.rglob(exe):
            return str(match)

    raise FileNotFoundError(
        f"Could not find '{name}'. Ensure FFmpeg is installed and on PATH."
    )


def find_blender() -> str:
    """Find blender.exe on PATH or inside Program Files."""
    found = shutil.which("blender")
    if found:
        return found

    pf = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Blender Foundation"
    if pf.exists():
        matches = sorted(pf.rglob("blender.exe"), reverse=True)
        if matches:
            return str(matches[0])

    raise FileNotFoundError("Could not find 'blender.exe'. Install Blender 5.x first.")
