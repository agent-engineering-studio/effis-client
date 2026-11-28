"""What the package promises about itself: its version, and what it imports."""

from __future__ import annotations

import ast
import subprocess
import sys
from pathlib import Path

import effis_client

SOURCES = Path(effis_client.__file__).parent

#: Never imported: the application, its core, and the sister libraries. Data
#: goes in and out as plain types; the joins live in limen-core.
BANNED = {
    "limen",
    "limen_core",
    "dpc_radar",
    "firms_client",
    "fwi_chain",
    "glofas_ewds",
    "egms_client",
    "ingv_shakemap",
    "ispra_idrogeo",
    "copernicus_ems",
    "imageserver_export",
}

#: Imported at module level by the package: the standard library and httpx.
REQUIRED = {"httpx"}


def imports(path: Path) -> list[tuple[str, bool]]:
    """Every module a file imports, and whether at module level."""
    tree = ast.parse(path.read_text())
    top_level = {id(node) for node in tree.body}
    found: list[tuple[str, bool]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found += [(alias.name.split(".")[0], id(node) in top_level) for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            found.append((node.module.split(".")[0], id(node) in top_level))
    return found


def test_version_is_exposed() -> None:
    assert effis_client.__version__


def test_no_sister_library_and_no_limen_is_imported() -> None:
    for path in sorted(SOURCES.rglob("*.py")):
        banned = {name for name, _ in imports(path)} & BANNED
        assert not banned, f"{path.name} imports {sorted(banned)}"


def test_the_package_imports_with_httpx_alone() -> None:
    """The extras (rasterio, geopandas, ...) are imported inside the functions
    that need them: `import effis_client` must not load any of them."""
    code = (
        "import sys, effis_client; "
        "print(sorted({m.split('.')[0] for m in sys.modules} & "
        "{'numpy', 'rasterio', 'geopandas', 'pyogrio', 'shapely', 'pandas', 'mcp'}))"
    )
    loaded = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    ).stdout.strip()
    assert loaded == "[]"
