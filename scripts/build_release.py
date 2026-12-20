"""Build the local workbench release archive.

Stages package data (tracked config → package copies, built UI → package
copy), verifies them against the tracked sources, and writes a versioned zip
with launch scripts. Never includes case data, credentials, audio or prior
archives.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERSION = "0.4.0"


def _copy_package_data() -> None:
    pkg = ROOT / "src" / "akiforensics"
    cfg_dir = pkg / "config"
    cfg_dir.mkdir(exist_ok=True)
    for name in ("thresholds.toml", "uvr_models.toml"):
        shutil.copy2(ROOT / "config" / name, cfg_dir / name)
    dist = ROOT / "web" / "dist"
    if not (dist / "index.html").is_file():
        raise SystemExit("web/dist is missing; run `npm run build` in web/ first")
    target = pkg / "web_dist"
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(dist, target)


def _verify() -> None:
    cfg = ROOT / "src" / "akiforensics" / "config" / "thresholds.toml"
    tracked = ROOT / "config" / "thresholds.toml"
    if hashlib.sha256(cfg.read_bytes()).hexdigest() != \
            hashlib.sha256(tracked.read_bytes()).hexdigest():
        raise SystemExit("packaged thresholds differ from the tracked source")
    if not (ROOT / "src" / "akiforensics" / "web_dist" / "index.html").is_file():
        raise SystemExit("packaged UI missing index.html")


def _zip(out: Path) -> None:
    include = ["src", "config", "web/dist", "docs/WORKBENCH_MANUAL.md",
               "README.md", "LICENSE", "pyproject.toml", "scripts/setup.cmd",
               "scripts/start.cmd"]
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        for item in include:
            path = ROOT / item
            if path.is_file():
                zf.write(path, item)
            elif path.is_dir():
                for fp in path.rglob("*"):
                    if "__pycache__" in fp.parts or fp.is_dir():
                        continue
                    if fp.suffix.lower() in (".flac", ".wav", ".mp3", ".m4a",
                                             ".sqlite3", ".zip", ".part"):
                        continue
                    zf.write(fp, fp.relative_to(ROOT))
        manifest = {
            "version": VERSION,
            "built_at": __import__("datetime").datetime.now(
                __import__("datetime").timezone.utc).isoformat(),
            "source_sha": _git_sha(),
        }
        zf.writestr("VERSION.json", json.dumps(manifest, indent=2))


def _git_sha() -> str:
    import subprocess
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT,
                              capture_output=True, text=True,
                              check=True).stdout.strip()
    except Exception:
        return "unknown"


def main(argv=None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    out = Path(argv[0]) if argv else ROOT / "release" / \
        f"AkiForensics-v{VERSION}-workbench.zip"
    _copy_package_data()
    _verify()
    out.parent.mkdir(parents=True, exist_ok=True)
    _zip(out)
    size = out.stat().st_size
    print(f"built {out} ({size} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
