"""Create a self-contained project venv from PyPI or a matching local wheel directory."""

import argparse
import os
import subprocess
import sys
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VENV = ROOT / ".venv"
PYTHON = VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
PROFILES = {
    "core": ["requirements.txt"],
    "dev": ["requirements-dev.txt"],
    "all": ["requirements-browser.txt", "requirements-mcp.txt"],
}


def main():
    parser = argparse.ArgumentParser(description="Create KotoDesk's private environment")
    parser.add_argument("--profile", choices=PROFILES, default="dev")
    parser.add_argument("--wheel-dir", type=Path)
    args = parser.parse_args()
    if sys.version_info[:2] != (3, 12):
        parser.error("Use CPython 3.12. On Windows run: py -3.12 scripts/setup_env.py")
    if not PYTHON.exists():
        venv.EnvBuilder(with_pip=True, clear=False).create(VENV)
    wheel_dir = args.wheel_dir or ROOT / "wheelhouse"
    command = [str(PYTHON), "-X", "utf8", "-m", "pip", "--disable-pip-version-check"]
    sources = []
    if args.wheel_dir or wheel_dir.is_dir():
        if not wheel_dir.is_dir():
            parser.error("Wheel directory not found")
        sources = ["--no-index", "--find-links", str(wheel_dir.resolve())]
    dependencies = [item for name in PROFILES[args.profile] for item in ("-r", name)]
    subprocess.run([*command, "install", *sources, *dependencies], check=True, cwd=ROOT)
    subprocess.run([*command, "check"], check=True, cwd=ROOT)
    print("Ready. Run .venv\\Scripts\\python.exe -X utf8 run.py on Windows.")


if __name__ == "__main__":
    main()
