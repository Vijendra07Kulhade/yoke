"""Build local wheels and verify extras outside both checkouts, without publishing."""

import argparse
import os
import subprocess
import sys
import tempfile
import venv
from pathlib import Path


def run(command: list[str], *, cwd: Path) -> None:
    subprocess.run(
        command,
        cwd=cwd,
        check=True,
        env={
            **os.environ,
            "PIP_CACHE_DIR": "/private/tmp/yoke-memory-pip-cache",
            "PIP_DISABLE_PIP_VERSION_CHECK": "1",
            "PYTHONPATH": "",
        },
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mem-base", type=Path, default=Path("../memory-svc"))
    parser.add_argument("--output-dir", type=Path)
    args = parser.parse_args()
    repository = Path(__file__).resolve().parents[1]
    library = args.mem_base.resolve()
    with tempfile.TemporaryDirectory(prefix="yoke-memory-wheel-") as temporary:
        root = (args.output_dir or Path(temporary)).resolve()
        root.mkdir(parents=True, exist_ok=True)
        app, sdk = root / "app", root / "sdk"
        if app.exists() or sdk.exists() or (root / "env").exists():
            parser.error(
                "Output directory must not contain previous artifacts or an env directory."
            )
        run([sys.executable, "-m", "build", "--outdir", str(app), str(repository)], cwd=root)
        run(
            [sys.executable, "-m", "build", "--wheel", "--outdir", str(sdk), str(library)], cwd=root
        )
        run([sys.executable, str(repository / "scripts/check_distribution.py"), str(app)], cwd=root)
        venv.create(root / "env", with_pip=True)
        python = str(root / "env/bin/python")
        constraints = root / "constraints.txt"
        constraints.write_text("mem-base @ " + next(sdk.glob("*.whl")).as_uri() + "\n")
        wheel = str(next(app.glob("*.whl")))
        run(
            [python, "-m", "pip", "install", "-c", str(constraints), wheel + "[mem-base]"], cwd=root
        )
        run([python, "-m", "pip", "check"], cwd=root)
        run(
            [
                python,
                "-I",
                "-c",
                (
                    "import sys,mem_base,yoke,mem0; from pathlib import Path; "
                    "from importlib.resources import files; "
                    "assert Path(mem_base.__file__).is_relative_to(sys.prefix); "
                    "assert Path(yoke.__file__).is_relative_to(sys.prefix); "
                    "assert 'postgres:' in files('yoke.memory').joinpath('resources/compose.yaml').read_text()"
                ),
            ],
            cwd=root,
        )
        run([python, "-m", "yoke", "memory", "--help"], cwd=root)
        run(
            [python, "-m", "pip", "install", "-c", str(constraints), wheel + "[mem-base,mcp]"],
            cwd=root,
        )
        run([python, "-m", "pip", "check"], cwd=root)
        print("Base, memory and combined extras passed clean installation.")
        if args.output_dir:
            print("Installed test interpreter: " + python)


if __name__ == "__main__":
    main()
