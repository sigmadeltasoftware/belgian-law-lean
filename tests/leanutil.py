"""Helpers that run `lake` for the tests."""
import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LAKE = shutil.which("lake") or str(Path.home() / ".elan" / "bin" / "lake")
PACKAGE_FILES = ["lean-toolchain", "lakefile.toml"]


def lake_build(target: str, cwd: Path) -> subprocess.CompletedProcess:
    """Build one lake target in `cwd`. The caller reads the return code."""
    env = dict(os.environ)
    env["PATH"] = str(Path(LAKE).parent) + os.pathsep + env.get("PATH", "")
    return subprocess.run([LAKE, "build", target], cwd=cwd, env=env,
                          capture_output=True, text=True, timeout=1800)


def copy_package(dst: Path, with_test_lib: bool = True) -> Path:
    """Copy the hand-written part of the package to `dst`. Generated data is not copied."""
    dst.mkdir(parents=True, exist_ok=True)
    for name in PACKAGE_FILES:
        shutil.copy(ROOT / name, dst / name)
    (dst / "BeLaw").mkdir(exist_ok=True)
    shutil.copy(ROOT / "BeLaw" / "Basic.lean", dst / "BeLaw" / "Basic.lean")
    (dst / "BeLaw.lean").write_text("import BeLaw.Basic\n")
    if with_test_lib:
        shutil.copytree(ROOT / "BeLawTest", dst / "BeLawTest", dirs_exist_ok=True)
        shutil.copy(ROOT / "BeLawTest.lean", dst / "BeLawTest.lean")
    return dst
