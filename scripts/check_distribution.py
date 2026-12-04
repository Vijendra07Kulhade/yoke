"""Inspect built archives and smoke-test a wheel without checkout dependencies."""

import os
from pathlib import Path, PurePosixPath
import subprocess
import sys
import tarfile
import tempfile
import venv
import zipfile


def main():
    distribution = Path(sys.argv[1] if len(sys.argv) > 1 else "dist").resolve()
    wheels = list(distribution.glob("*.whl"))
    sources = list(distribution.glob("*.tar.gz"))
    if len(wheels) != 1 or len(sources) != 1:
        raise SystemExit("Expected exactly one wheel and one source archive in the directory")
    forbidden = {
        ".agents",
        ".aws",
        ".codex",
        ".git",
        ".venv",
        ".vk_harness",
        ".yoke",
        "__pycache__",
        "final-evaluations",
    }
    with zipfile.ZipFile(wheels[0]) as archive:
        wheel_names = archive.namelist()
        for name in wheel_names:
            if not (name.startswith("yoke/") or name.split("/")[0].endswith(".dist-info")):
                raise SystemExit(f"Unexpected wheel content: {name}")
        if not any(name.endswith("/licenses/LICENSE") for name in wheel_names):
            raise SystemExit("Wheel is missing its license")
    with tarfile.open(sources[0]) as archive:
        source_names = archive.getnames()
    for name in wheel_names + source_names:
        parts = PurePosixPath(name).parts
        if forbidden.intersection(parts) or any(part.startswith(".env") for part in parts):
            raise SystemExit(f"Private or generated content in distribution: {name}")
    source_paths = {"/".join(PurePosixPath(name).parts[1:]) for name in source_names}
    required = {"LICENSE", "README.md", "pyproject.toml", "src/yoke/__main__.py"}
    if not required.issubset(source_paths):
        raise SystemExit("Source archive is missing required build inputs")
    with tempfile.TemporaryDirectory(prefix="yoke-install-") as directory:
        root = Path(directory)
        environment = root / "venv"
        venv.EnvBuilder(with_pip=True).create(environment)
        binaries = environment / ("Scripts" if os.name == "nt" else "bin")
        python = binaries / ("python.exe" if os.name == "nt" else "python")
        cli = binaries / ("yoke.exe" if os.name == "nt" else "yoke")
        env = {key: value for key, value in os.environ.items() if key != "PYTHONPATH"}
        commands = [
            [str(python), "-m", "pip", "install", "--no-index", "--no-deps", str(wheels[0])],
            [str(cli), "--help"],
            [str(python), "-I", "-m", "yoke", "--help"],
            [str(python), "-I", "-m", "yoke.app.container_smoke", "--check-only"],
            [str(python), "-m", "pip", "check"],
        ]
        for command in commands:
            subprocess.run(command, cwd=root, env=env, check=True)
    print("Archive contents and clean base installation passed.")


if __name__ == "__main__":
    main()
