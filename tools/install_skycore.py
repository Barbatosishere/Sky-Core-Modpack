"""Historical 0.1.0 installer. Use install_entropy_release.py for the reviewed 0.1.1 upgrade."""

from __future__ import annotations

import hashlib
import json
import tomllib
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = Path("E:/mods/Sky Core/dist/skycore-0.1.0-neoforge-1.21.1.jar")
DESTINATION = ROOT / "minecraft/mods" / SOURCE.name
EXPECTED_SHA256 = "4f1813259d32b5f9919a100a4a50e7091a58586a64944e1c4c29889befe7b67d"
EXPECTED_SIZE = 78_494


def main() -> None:
    if (ROOT / 'minecraft/mods/skycore-0.1.1-neoforge-1.21.1.jar').exists():
        raise RuntimeError('0.1.1 is installed; do not downgrade only the JAR. Use the full matching rollback backup.')
    payload = SOURCE.read_bytes()
    digest = hashlib.sha256(payload).hexdigest()
    if digest != EXPECTED_SHA256 or len(payload) != EXPECTED_SIZE:
        raise ValueError("Release size/hash differs from Sky Core's verified handover")
    with zipfile.ZipFile(SOURCE) as jar:
        meta = tomllib.loads(jar.read("META-INF/neoforge.mods.toml").decode("utf-8"))
        if not any(m["modId"] == "skycore" and m["version"] == "0.1.0" for m in meta["mods"]):
            raise ValueError("Unexpected core mod ID or version")
        if any("/qa/" in name or "/gametest/" in name.lower() or name.startswith("META-INF/jarjar/") for name in jar.namelist()):
            raise ValueError("Release unexpectedly includes QA classes or nested dependencies")
    for path in DESTINATION.parent.glob("*.jar"):
        if path == DESTINATION:
            continue
        with zipfile.ZipFile(path) as jar:
            if "META-INF/neoforge.mods.toml" in jar.namelist():
                mods = tomllib.loads(jar.read("META-INF/neoforge.mods.toml").decode("utf-8-sig")).get("mods", [])
                if any(m.get("modId") == "skycore" for m in mods):
                    raise ValueError(f"Another core is already installed: {path.name}")
    if DESTINATION.exists():
        if hashlib.sha256(DESTINATION.read_bytes()).hexdigest() != digest:
            raise ValueError("An existing destination differs; refusing to replace it")
    else:
        with DESTINATION.open("xb") as stream:
            stream.write(payload)
    if hashlib.sha256(DESTINATION.read_bytes()).hexdigest() != digest:
        raise ValueError("Installed file hash differs")
    receipt_path = ROOT / "docs/pack/skycore-installation.json"
    if not receipt_path.exists():
        receipt = {
            "schema_version": 1,
            "status": "installed_runtime_integration_pending",
            "source": str(SOURCE),
            "file": str(DESTINATION.relative_to(ROOT)).replace("\\", "/"),
            "version": "0.1.0", "bytes": len(payload), "sha256": digest,
            "installed_at_utc": datetime.now(timezone.utc).isoformat(),
            "upstream_verification": "E:/mods/Sky Core/docs/verification-v1.md",
            "original_jars_replaced": False,
        }
        receipt_path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Installed {DESTINATION.name}: {len(payload)} bytes; SHA-256 {digest}")


if __name__ == "__main__":
    main()
