"""Bundle the regulation registry into the wheel from either build location.

From the repository checkout the registry is at ../regs/registry.yaml. From the source
distribution it is at regs/registry.yaml (the sdist copies it there). The wheel always gets it at
recount_engine/data/registry.yaml, and the build fails loudly if neither copy exists.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from hatchling.builders.hooks.plugin.interface import BuildHookInterface

TARGET = "recount_engine/data/registry.yaml"


class CustomBuildHook(BuildHookInterface):  # type: ignore[type-arg]
    def initialize(self, version: str, build_data: dict[str, Any]) -> None:
        if self.target_name != "wheel":
            return
        root = Path(self.root)
        for candidate in (root.parent / "regs" / "registry.yaml", root / "regs" / "registry.yaml"):
            if candidate.is_file():
                build_data["force_include"][str(candidate)] = TARGET
                return
        raise FileNotFoundError("regs/registry.yaml not found; the engine cannot explain results")
