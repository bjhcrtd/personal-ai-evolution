#!/usr/bin/env python3
"""Release pre-flight check for Personal AI Evolution (stdlib only).

What it does
------------
1. Reads pyproject.toml / src/personal_ai_evolution/__init__.py and checks the
   packaging contract (name, version, requires-python, zero runtime deps, pae).
2. Copies the repository to a temporary directory (the working tree is never
   modified) and builds a wheel there, using ``python -m build`` when available
   or ``python -m pip wheel --no-deps`` otherwise.
3. Inspects the wheel: package modules, console script, METADATA, LICENSE and
   every file under src/personal_ai_evolution/assets/ (package data).
4. Creates a throwaway virtual environment, installs the wheel offline with
   --no-deps and runs the installed ``pae --help`` / ``pae --version``.
   PAE_HOME / HOME / USERPROFILE point at the temporary directory, so the real
   ~/.pae is never touched and no user secrets are read.

Exit codes
----------
0  PASS     all executable checks passed (warnings may be listed)
1  FAIL     a real packaging / metadata / installation defect was found
2  SKIPPED  the local toolchain cannot build (missing pip/venv, no network for
            build requirements such as setuptools). Nothing is claimed as passed.

Optional: --require-assets turns a missing/empty assets directory into a FAIL,
which is useful once the packaged skills/templates migration is complete.
"""
from __future__ import annotations

import argparse
import email.parser
import email.policy
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

REPO_ROOT = Path(__file__).resolve().parents[1]
PACKAGE = "personal_ai_evolution"
VERSION_RE = re.compile(r"""^__version__\s*=\s*["']([^"']+)["']""", re.MULTILINE)

IGNORED_DIRS = {
    ".git", ".hg", ".svn", ".venv", "venv", "env", "build", "dist",
    "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".tox",
    ".nox", "node_modules", ".idea", ".vscode",
}
NETWORK_HINTS = (
    "Could not find a version that satisfies the requirement",
    "No matching distribution found",
    "Failed to establish a new connection",
    "NewConnectionError",
    "ConnectTimeoutError",
    "ReadTimeoutError",
    "ProxyError",
    "Temporary failure in name resolution",
    "Network is unreachable",
    "getaddrinfo failed",
    "SSLError",
    "No module named pip",
)


class Report:
    def __init__(self) -> None:
        self.problems: list[str] = []
        self.warnings: list[str] = []
        self.skips: list[str] = []

    def ok(self, message: str) -> None:
        print(f"PASS  {message}", flush=True)

    def fail(self, message: str) -> None:
        self.problems.append(message)
        print(f"FAIL  {message}", flush=True)

    def warn(self, message: str) -> None:
        self.warnings.append(message)
        print(f"WARN  {message}", flush=True)

    def skip(self, message: str) -> None:
        self.skips.append(message)
        print(f"SKIP  {message}", flush=True)


def step(title: str) -> None:
    print(f"\n== {title} ==", flush=True)


def tail(text: str, lines: int = 40) -> str:
    parts = (text or "").strip().splitlines()
    return "\n".join(parts[-lines:])


def run(cmd: list[str], cwd: Path | None = None, env: dict | None = None,
        timeout: int = 900) -> tuple[int | None, str]:
    try:
        proc = subprocess.run(
            cmd, cwd=str(cwd) if cwd else None, env=env, timeout=timeout,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
            encoding="utf-8", errors="replace",
        )
        return proc.returncode, proc.stdout or ""
    except FileNotFoundError as exc:
        return None, f"executable not found: {exc}"
    except subprocess.TimeoutExpired as exc:
        out = exc.stdout or ""
        if isinstance(out, bytes):
            out = out.decode("utf-8", "replace")
        return None, f"timed out after {timeout}s\n{out}"
    except OSError as exc:
        return None, f"could not start process: {exc}"


def read_code_version() -> str | None:
    init = REPO_ROOT / "src" / PACKAGE / "__init__.py"
    try:
        match = VERSION_RE.search(init.read_text(encoding="utf-8"))
    except OSError:
        return None
    return match.group(1) if match else None


def load_pyproject(report: Report) -> dict | None:
    path = REPO_ROOT / "pyproject.toml"
    if not path.is_file():
        report.fail("pyproject.toml is missing")
        return None
    try:
        import tomllib  # Python 3.11+
    except ModuleNotFoundError:
        report.skip("static pyproject.toml checks need tomllib (Python 3.11+); the build still validates the file")
        return None
    try:
        with path.open("rb") as handle:
            return tomllib.load(handle)
    except Exception as exc:  # tomllib.TOMLDecodeError
        report.fail(f"pyproject.toml is not valid TOML: {exc}")
        return None


def check_static_metadata(data: dict, code_version: str, report: Report) -> None:
    project = data.get("project", {})
    build = data.get("build-system", {})
    expected = [
        ("build-system.build-backend", build.get("build-backend"), "setuptools.build_meta"),
        ("project.name", project.get("name"), "personal-ai-evolution"),
        ("project.requires-python", project.get("requires-python"), ">=3.10"),
        ("project.scripts.pae", project.get("scripts", {}).get("pae"),
         "personal_ai_evolution.cli:main"),
    ]
    for label, actual, wanted in expected:
        if actual == wanted:
            report.ok(f"{label} == {wanted!r}")
        else:
            report.fail(f"{label} is {actual!r}, expected {wanted!r}")

    deps = project.get("dependencies", [])
    if deps:
        report.fail(f"project.dependencies must be empty, found {deps!r}")
    else:
        report.ok("project.dependencies is empty (zero runtime dependencies)")

    dynamic = project.get("dynamic", [])
    if "version" in project and "version" not in dynamic:
        if project["version"] == code_version:
            report.ok(f"project.version == __version__ == {code_version}")
        else:
            report.fail(
                f"project.version {project['version']!r} != {PACKAGE}.__version__ {code_version!r}"
            )
    else:
        attr = (data.get("tool", {}).get("setuptools", {}).get("dynamic", {})
                .get("version", {}).get("attr"))
        if attr == f"{PACKAGE}.__version__":
            report.ok(f"version is dynamic from {attr} (currently {code_version})")
        else:
            report.fail(f"dynamic version attr is {attr!r}, expected '{PACKAGE}.__version__'")

    license_value = project.get("license")
    if isinstance(license_value, str) and license_value == "MIT":
        report.ok("project.license == 'MIT' (SPDX expression)")
    elif isinstance(license_value, dict) and license_value.get("text") == "MIT":
        report.ok("project.license text == 'MIT'")
    else:
        report.fail(f"project.license is {license_value!r}, expected MIT")

    package_data = data.get("tool", {}).get("setuptools", {}).get("package-data", {})
    patterns = package_data.get(PACKAGE, [])
    if not any("assets" in pattern for pattern in patterns):
        report.fail(f"tool.setuptools.package-data.{PACKAGE} has no assets pattern: {patterns!r}")
    else:
        report.ok(f"package-data patterns for assets: {patterns!r}")


def copy_project(destination: Path) -> None:
    def ignore(_directory: str, names: list[str]) -> set[str]:
        skipped = set()
        for name in names:
            if name in IGNORED_DIRS or name.endswith((".egg-info", ".pyc", ".pyo")):
                skipped.add(name)
            elif name == ".pae" or name.startswith((".pae-", ".pae-test")):
                skipped.add(name)
        return skipped

    shutil.copytree(REPO_ROOT, destination, ignore=ignore, symlinks=False)


def write_checksums(directory: Path, artifacts: list[Path]) -> Path:
    """Record the exact bytes exported by this run, keeping retries reproducible."""
    lines: list[str] = []
    for artifact in sorted(artifacts, key=lambda item: item.name):
        digest = hashlib.sha256()
        with artifact.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        lines.append(f"{digest.hexdigest()}  {artifact.name}")
    manifest = directory / "SHA256SUMS.txt"
    temporary = manifest.with_name(manifest.name + ".tmp")
    temporary.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    os.replace(temporary, manifest)
    return manifest


def build_artifacts(python: str, project: Path, dist: Path, report: Report
                    ) -> tuple[str, Path | None]:
    """Return (status, wheel). status is 'ok', 'skip' or 'fail'."""
    env = os.environ.copy()
    env["PIP_DISABLE_PIP_VERSION_CHECK"] = "1"
    env["PIP_NO_INPUT"] = "1"

    has_build, _ = run([python, "-c", "import build"], cwd=project, env=env, timeout=60)
    if has_build == 0:
        print("builder: python -m build (sdist + wheel, build isolation)", flush=True)
        cmd = [python, "-m", "build", "--outdir", str(dist), str(project)]
    else:
        print("builder: python -m pip wheel --no-deps (wheel only, build isolation)", flush=True)
        cmd = [python, "-m", "pip", "wheel", "--no-deps", "--disable-pip-version-check",
               "--no-input", "--wheel-dir", str(dist), str(project)]

    code, output = run(cmd, cwd=project, env=env)
    if code != 0:
        print(tail(output), flush=True)
        if any(hint in output for hint in NETWORK_HINTS):
            report.skip(
                "could not build in this environment: the PEP 517 build backend "
                "(setuptools) or pip is unavailable offline. No pass is claimed."
            )
            return "skip", None
        report.fail(f"wheel build failed (exit {code})")
        return "fail", None

    wheels = sorted(dist.glob("*.whl"))
    if not wheels:
        report.fail(f"build reported success but produced no wheel in {dist}")
        return "fail", None
    wheel = wheels[0]
    report.ok(f"wheel built: {wheel.name}")
    return "ok", wheel


def check_sdist_if_present(dist: Path, report: Report) -> None:
    sdists = sorted(dist.glob("*.tar.gz"))
    if not sdists:
        report.warn("sdist was not built (python -m build is not installed in the chosen interpreter); run `python -m build` to verify the sdist too")
        return
    sdist = sdists[0]
    try:
        with tarfile.open(sdist, "r:gz") as archive:
            names = set(archive.getnames())
    except (tarfile.TarError, OSError) as exc:
        report.fail(f"cannot read sdist {sdist.name}: {exc}")
        return
    roots = {name.split("/")[0] for name in names}
    if len(roots) != 1:
        report.fail(f"sdist must contain a single top-level directory, found {sorted(roots)!r}")
        return
    root = roots.pop()
    required = ["pyproject.toml", "README.md", "LICENSE",
                f"src/{PACKAGE}/__init__.py", f"src/{PACKAGE}/cli.py"]
    missing = [item for item in required if f"{root}/{item}" not in names]
    assets_dir = REPO_ROOT / "src" / PACKAGE / "assets"
    if assets_dir.is_dir():
        for path in sorted(assets_dir.rglob("*")):
            if path.is_file() and "__pycache__" not in path.parts:
                rel = path.relative_to(REPO_ROOT).as_posix()
                if f"{root}/{rel}" not in names:
                    missing.append(rel)
    if missing:
        report.fail(f"sdist {sdist.name} is missing: {', '.join(missing[:10])}")
    else:
        report.ok(f"sdist built and contains pyproject, README, LICENSE, package sources and assets: {sdist.name}")


def inspect_wheel(wheel: Path, code_version: str, report: Report) -> None:
    with zipfile.ZipFile(wheel) as archive:
        names = set(archive.namelist())
        dist_infos = sorted({
            name.split("/")[0] for name in names
            if name.split("/")[0].endswith(".dist-info")
        })
        if len(dist_infos) != 1:
            report.fail(f"expected exactly one .dist-info directory in wheel, found {dist_infos!r}")
            return
        dist_info = dist_infos[0]

        required = [
            f"{PACKAGE}/__init__.py", f"{PACKAGE}/__main__.py", f"{PACKAGE}/cli.py",
            f"{PACKAGE}/engine.py", f"{PACKAGE}/lineage.py", f"{PACKAGE}/publish.py",
            f"{PACKAGE}/skills.py",
            f"{dist_info}/METADATA", f"{dist_info}/WHEEL",
            f"{dist_info}/RECORD", f"{dist_info}/entry_points.txt",
        ]
        missing = [item for item in required if item not in names]
        if missing:
            report.fail(f"wheel is missing: {', '.join(missing)}")
        else:
            report.ok("wheel contains the package modules and dist-info records")

        top_level = {PurePosixPath(name).parts[0] for name in names if name and not name.endswith("/")}
        unexpected = sorted(top_level - {PACKAGE, dist_info})
        if unexpected:
            report.fail(f"wheel top level contains unexpected entries: {unexpected!r}")
        else:
            report.ok(f"wheel top level contains only {PACKAGE}/ and {dist_info}/")

        meta = email.parser.BytesParser(policy=email.policy.compat32).parsebytes(
            archive.read(f"{dist_info}/METADATA")
        )
        actual_version = meta.get("Version")
        if meta.get("Name") == "personal-ai-evolution":
            report.ok("METADATA Name == personal-ai-evolution")
        else:
            report.fail(f"METADATA Name is {meta.get('Name')!r}")
        if actual_version == code_version:
            report.ok(f"METADATA Version == __version__ == {actual_version}")
        else:
            report.fail(f"METADATA Version {actual_version!r} != __version__ {code_version!r}")
        if meta.get("Requires-Python") == ">=3.10":
            report.ok("METADATA Requires-Python == >=3.10")
        else:
            report.fail(f"METADATA Requires-Python is {meta.get('Requires-Python')!r}")
        requires = meta.get_all("Requires-Dist") or []
        if requires:
            report.fail(f"METADATA declares runtime dependencies: {requires!r}")
        else:
            report.ok("METADATA declares no Requires-Dist (zero runtime dependencies)")
        license_expr = meta.get("License-Expression") or ""
        license_text = meta.get("License") or ""
        if license_expr == "MIT" or "MIT" in license_text:
            report.ok("METADATA license is MIT")
        else:
            report.fail(f"METADATA license is not MIT (License-Expression={license_expr!r}, License={license_text!r})")
        content_type = meta.get("Description-Content-Type") or ""
        if content_type.startswith("text/markdown"):
            report.ok(f"METADATA Description-Content-Type == {content_type}")
        else:
            report.fail(f"METADATA Description-Content-Type is {content_type!r}, expected text/markdown")
        has_license_file = any(
            name == f"{dist_info}/licenses/LICENSE" or name == f"{dist_info}/LICENSE"
            for name in names
        )
        if has_license_file:
            report.ok("LICENSE is shipped inside dist-info")
        else:
            report.fail("LICENSE is not shipped inside dist-info")

        entry_points = archive.read(f"{dist_info}/entry_points.txt").decode("utf-8", "replace")
        if re.search(r"^\s*pae\s*=\s*personal_ai_evolution\.cli:main\s*$", entry_points, re.MULTILINE):
            report.ok("entry_points.txt declares console script pae = personal_ai_evolution.cli:main")
        else:
            report.fail(f"entry_points.txt lacks the pae console script: {entry_points!r}")

    assets_dir = REPO_ROOT / "src" / PACKAGE / "assets"
    if not assets_dir.is_dir():
        report.warn("src/personal_ai_evolution/assets/ does not exist yet; package-data globs were not exercised")
        return
    expected = [
        path.relative_to(REPO_ROOT / "src").as_posix()
        for path in sorted(assets_dir.rglob("*"))
        if path.is_file() and "__pycache__" not in path.parts
    ]
    if not expected:
        report.warn("src/personal_ai_evolution/assets/ is empty; package-data globs were not exercised")
        return
    missing_assets = [rel for rel in expected if rel not in names]
    if missing_assets:
        report.fail(
            f"{len(missing_assets)} of {len(expected)} asset files are missing from the wheel: "
            + ", ".join(missing_assets[:8])
        )
    else:
        report.ok(f"all {len(expected)} asset files under src/{PACKAGE}/assets/ are packaged in the wheel")


def find_venv_paths(venv_dir: Path) -> tuple[Path, Path]:
    if os.name == "nt":
        return venv_dir / "Scripts" / "python.exe", venv_dir / "Scripts" / "pae.exe"
    return venv_dir / "bin" / "python", venv_dir / "bin" / "pae"


def check_install(python: str, wheel: Path, tmp: Path, code_version: str, report: Report
                  ) -> str:
    """Install the wheel into a throwaway venv and smoke-test it. Returns ok/skip/fail."""
    venv_dir = tmp / "venv"
    code, output = run([python, "-m", "venv", str(venv_dir)], cwd=tmp, timeout=300)
    if code != 0:
        print(tail(output), flush=True)
        report.skip(
            "could not create a throwaway virtual environment (python -m venv failed); "
            "installation was not verified. No pass is claimed."
        )
        return "skip"
    venv_python, pae = find_venv_paths(venv_dir)
    if not venv_python.is_file():
        report.fail(f"virtual environment is incomplete: missing {venv_python.name}")
        return "fail"
    report.ok("throwaway virtual environment created")

    code, output = run(
        [str(venv_python), "-m", "pip", "install", "--no-index", "--no-deps",
         "--disable-pip-version-check", "--no-input", str(wheel)],
        cwd=tmp, timeout=300,
    )
    if code != 0:
        print(tail(output), flush=True)
        report.fail(f"offline install of the wheel failed (exit {code})")
        return "fail"
    report.ok("wheel installed offline with --no-deps --no-index (no network, no third-party packages)")
    if not pae.is_file():
        report.fail(f"console script {pae.name} was not created by the wheel install")
        return "fail"
    report.ok(f"console script created at {pae.relative_to(venv_dir).as_posix()}")

    home = tmp / "home"
    home.mkdir(exist_ok=True)
    run_cwd = tmp / "run-cwd"
    run_cwd.mkdir(exist_ok=True)
    env = os.environ.copy()
    for key in ("PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV", "PYTHONSTARTUP"):
        env.pop(key, None)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PAE_HOME"] = str(home / ".pae")
    env["HOME"] = str(home)
    env["USERPROFILE"] = str(home)
    pae_home_existed_before_bootstrap = (home / ".pae").exists()

    code, output = run([str(pae), "--help"], cwd=run_cwd, env=env, timeout=120)
    if code == 0 and "usage:" in output.lower():
        report.ok("installed console script `pae --help` exits 0 and prints usage")
    else:
        print(tail(output), flush=True)
        report.fail(f"installed `pae --help` failed (exit {code})")

    code, output = run([str(pae), "--version"], cwd=run_cwd, env=env, timeout=120)
    if code == 0 and code_version in output:
        report.ok(f"installed `pae --version` reports {output.strip()!r}")
    else:
        print(tail(output), flush=True)
        report.fail(f"installed `pae --version` failed or reported the wrong version (exit {code})")

    code, output = run(
        [str(venv_python), "-c",
         "import personal_ai_evolution as p; print(p.__file__); print(p.__version__)"],
        cwd=run_cwd, env=env, timeout=120,
    )
    lines = output.strip().splitlines()
    if code == 0 and lines:
        module_path = Path(lines[0]).resolve()
        try:
            inside_venv = venv_dir.resolve() in module_path.parents
        except OSError:
            inside_venv = False
        if inside_venv and len(lines) > 1 and lines[1].strip() == code_version:
            report.ok(f"import resolves to the installed copy ({module_path.relative_to(venv_dir.resolve())})")
        else:
            report.fail(f"import did not resolve to the installed wheel copy: {output.strip()!r}")
    else:
        print(tail(output), flush=True)
        report.fail(f"importing the installed package failed (exit {code})")

    # Functional packaging check: let the installed CLI bootstrap a generic host
    # inside the temp workspace. This proves skills/templates are readable from
    # the installed assets/ directory, not just present in the zip listing.
    code, output = run([str(pae), "install", "--help"], cwd=run_cwd, env=env, timeout=120)
    if code == 0:
        report.ok("`pae install --help` works (install alias available)")
    else:
        report.warn("`pae install --help` is not available in this build; the smoke test uses `pae bootstrap`")
    ws = tmp / "ws"
    ws.mkdir(exist_ok=True)
    code, output = run(
        [str(pae), "bootstrap", "--host", "generic", "--workspace", str(ws), "--json"],
        cwd=run_cwd, env=env, timeout=180,
    )
    if code != 0:
        print(tail(output), flush=True)
        report.fail(f"isolated `pae bootstrap --host generic` failed (exit {code})")
    else:
        try:
            info = json.loads(output.strip())
        except ValueError:
            info = {}
        skill_src = str(info.get("skill_source", ""))
        skill_ok = (ws / "skills" / "personal-ai-evolution" / "SKILL.md").is_file()
        rules_file = ws / "AGENTS.md"
        rules_ok = rules_file.is_file() and "<!-- PAE:BEGIN -->" in rules_file.read_text(encoding="utf-8", errors="replace")
        src_inside = bool(skill_src) and venv_dir.resolve() in Path(skill_src).resolve().parents
        if skill_ok and rules_ok and src_inside:
            report.ok("isolated `pae bootstrap --host generic` copied the core skill and wrote AGENTS.md from packaged assets")
        else:
            report.fail(
                "isolated bootstrap did not use packaged assets as expected "
                f"(skill_source={skill_src!r}, skill_copied={skill_ok}, rules_written={rules_ok})"
            )

    # Never assert on the real vault having been created or not; just report what the sandbox saw.
    if pae_home_existed_before_bootstrap:
        report.warn("`pae --help`/`--version` touched PAE_HOME inside the temp dir (isolated); check CLI imports for side effects")
    return "ok"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build, install and smoke-test Personal AI Evolution in a throwaway directory.")
    parser.add_argument("--python", default=sys.executable,
                        help="interpreter used to build and to create the throwaway venv (default: current)")
    parser.add_argument("--require-assets", action="store_true",
                        help="fail when src/personal_ai_evolution/assets/ is missing or empty")
    parser.add_argument("--keep-temp", action="store_true",
                        help="keep the temporary directory for inspection")
    parser.add_argument("--out-dir", default=None,
                        help="copy the built wheel/sdist into this directory before temp cleanup (e.g. dist)")
    args = parser.parse_args(argv)

    report = Report()
    print(f"repository: {REPO_ROOT}")
    print(f"python:     {args.python}")

    step("1. static packaging contract")
    data = load_pyproject(report)
    code_version = read_code_version()
    if code_version is None:
        report.fail(f"could not read __version__ from src/{PACKAGE}/__init__.py")
    else:
        report.ok(f"code version from src/{PACKAGE}/__init__.py: {code_version}")
    for required in ("README.md", "LICENSE"):
        if (REPO_ROOT / required).is_file():
            report.ok(f"{required} exists")
        else:
            report.fail(f"{required} is missing at the repository root")
    if data is not None and code_version is not None:
        check_static_metadata(data, code_version, report)

    assets_dir = REPO_ROOT / "src" / PACKAGE / "assets"
    if args.require_assets:
        if not assets_dir.is_dir() or not any(p.is_file() for p in assets_dir.rglob("*")):
            report.fail("--require-assets: src/personal_ai_evolution/assets/ is missing or empty")

    if report.problems:
        print("\nRESULT: FAIL (static checks failed; build skipped)")
        return 1

    tmp_handle = tempfile.mkdtemp(prefix="pae-release-check-") if args.keep_temp else tempfile.TemporaryDirectory(prefix="pae-release-check-")
    tmp = Path(tmp_handle if args.keep_temp else tmp_handle.name)
    overall = "ok"
    try:
        step("2. build in a temporary copy of the repository")
        project_copy = tmp / "project"
        copy_project(project_copy)
        report.ok(f"repository copied to temp: {project_copy}")
        dist = tmp / "dist"
        dist.mkdir()
        status, wheel = build_artifacts(args.python, project_copy, dist, report)
        if args.out_dir and any(dist.glob("*")):
            out_dir = Path(args.out_dir).resolve()
            out_dir.mkdir(parents=True, exist_ok=True)
            exported: list[Path] = []
            for artifact in sorted(dist.glob("*")):
                if artifact.is_file() and not artifact.name.startswith("."):
                    target = out_dir / artifact.name
                    shutil.copy2(artifact, target)
                    exported.append(target)
                    report.ok(f"artifact saved: {target}")
            if exported:
                manifest = write_checksums(out_dir, exported)
                report.ok(f"checksum manifest updated: {manifest}")
        if status != "ok" or wheel is None:
            overall = status if status == "skip" else "fail"
        else:
            check_sdist_if_present(dist, report)
            step("3. inspect wheel contents and metadata")
            inspect_wheel(wheel, code_version, report)
            step("4. install into a throwaway venv and run `pae`")
            install_status = check_install(args.python, wheel, tmp, code_version, report)
            if install_status == "skip" and not report.problems:
                overall = "skip"
    finally:
        if args.keep_temp:
            print(f"\ntemp dir kept: {tmp}")
        else:
            tmp_handle.cleanup()  # type: ignore[union-attr]

    print("\n" + "=" * 64)
    for warning in report.warnings:
        print(f"WARN  {warning}")
    for skip in report.skips:
        print(f"SKIP  {skip}")
    if report.problems:
        for problem in report.problems:
            print(f"FAIL  {problem}")
        print(f"RESULT: FAIL ({len(report.problems)} problem(s), {len(report.warnings)} warning(s))")
        return 1
    if overall == "skip":
        print(f"RESULT: SKIPPED ({len(report.skips)} reason(s)); nothing is claimed as verified")
        return 2
    print(f"RESULT: PASS -- wheel built, inspected, installed offline and `pae` runs ({len(report.warnings)} warning(s))")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
