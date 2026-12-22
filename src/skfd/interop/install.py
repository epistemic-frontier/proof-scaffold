"""Acquire a proof unit without importing it or modifying the current interpreter."""

from __future__ import annotations

import argparse
import importlib.metadata
import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal

from skfd.lint.packages import FILENAME, read_specs

from .mm import collect
from .project import read_project, wheel_project
from .store import NAME, Manifest, digest, pin_differences, roots, validate_name


def _run(command: list[str], cwd: Path, *, git: bool = False) -> str:
    env = dict(os.environ)
    if git:
        env["GIT_TERMINAL_PROMPT"] = "0"
        if env.get("SSL_CERT_FILE"):
            env.setdefault("GIT_SSL_CAINFO", env["SSL_CERT_FILE"])
    result = subprocess.run(
        command, cwd=cwd, env=env, capture_output=True, text=True, timeout=300
    )
    if result.returncode:
        raise ValueError(result.stderr.strip() or "Package acquisition failed")
    return result.stdout.strip()


def _github(spec: str, checkout: Path, ref: str | None) -> tuple[str, str]:
    repo, _, revision = (
        spec.removeprefix("github:").removeprefix("https://github.com/").partition("@")
    )
    repo = repo.rstrip("/").removesuffix(".git")
    if not re.fullmatch(NAME + "/" + NAME, repo):
        raise ValueError("Expected github:OWNER/REPO[@REF]")
    if revision and ref:
        raise ValueError("Choose one Git revision")
    revision = ref or revision or "HEAD"
    if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_./-]*", revision) or ".." in revision:
        raise ValueError("Invalid Git revision")
    url = "https://github.com/" + repo + ".git"
    checkout.mkdir()

    def run(*args: str) -> str:
        return _run(["git", *args], checkout, git=True)

    run("init", "--quiet")
    run("fetch", "--quiet", "--no-tags", "--depth=1", url, revision)
    sha = run("rev-parse", "--verify", "FETCH_HEAD^{commit}")
    run("checkout", "--quiet", "--detach", sha)
    return url, sha


def _wheel(spec: str, dest: Path, index_url: str | None) -> tuple[str, str, list[str]]:
    uv = shutil.which("uv")
    command = (
        [uv, "pip", "install", "--python", sys.executable, "--link-mode", "copy"]
        if uv
        else [
            sys.executable,
            "-m",
            "pip",
            "install",
            "--disable-pip-version-check",
            "--no-compile",
        ]
    )
    command.extend(["--no-deps", "--only-binary", ":all:", "--target", str(dest)])
    if spec.endswith(".whl") and Path(spec).is_file():
        command.append("--no-index")
    else:
        if not re.fullmatch(NAME + r"(?:==[A-Za-z0-9_.+!-]+)?", spec):
            raise ValueError(
                "Expected a local source, github:OWNER/REPO or pypi:NAME[==VERSION]"
            )
        command.extend(["--index-url", index_url or "https://pypi.org/simple"])
    _run([*command, spec], dest.parent)
    (dist,) = importlib.metadata.distributions(path=[str(dest)])
    return dist.metadata["Name"], dist.version, list(dist.requires or [])


def _copy(src: Path, dest: Path) -> None:
    if src.is_symlink():
        raise ValueError("Select a regular package directory or file")
    if src.is_file():
        if src.suffix not in (".mm", ".py"):
            raise ValueError("Expected a .py or .mm file")
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dest)
        return
    if not src.is_dir():
        raise ValueError(f"Source not found: {src}")
    ignored = {
        ".git",
        ".venv",
        "target",
        "build",
        "__pycache__",
        ".skfd-packages",
        "node_modules",
        ".env",
    }

    def omit(directory: str, entries: list[str]) -> set[str]:
        return {
            n
            for n in entries
            if n in ignored
            or n.endswith(".pyc")
            or n.startswith(".env.")
            or (Path(directory) / n).resolve() in dest.parents
        }

    shutil.copytree(src, dest, symlinks=True, ignore=omit)


def _entry(folder: Path, entry: str | None, language: str | None) -> Path:
    if entry:
        f = folder / entry
        if (
            Path(entry).is_absolute()
            or ".." in Path(entry).parts
            or not f.is_file()
            or not f.resolve().is_relative_to(folder.resolve())
            or f.suffix not in (".py", ".mm")
            or (language and f.suffix != "." + language)
        ):
            raise ValueError(
                "Invalid --entry, expected a relative path to a .mm or .py file"
            )
        return f
    if language != "mm":
        builds = {
            p.parent for name in ("build.py", "_build.py") for p in folder.rglob(name)
        }
        if len(builds) == 1:
            base = builds.pop()
            return base / (
                "_build.py" if (base / "_build.py").is_file() else "build.py"
            )
        if builds:
            raise ValueError("Multiple Python build modules, select --entry")
    files = [
        f
        for f in folder.rglob("*")
        if f.is_file()
        and f.suffix in (("." + language,) if language else (".mm", ".py"))
        and f.name != "__init__.py"
    ]
    if len(files) != 1:
        raise ValueError("Expected one proof entry, select --entry")
    return files[0]


def _requires(reqs: list[str]) -> list[str]:
    deps = []
    for req in reqs:
        match = re.match(NAME, req)
        if (
            match
            and ";" not in req
            and match.group(0).lower().replace("_", "-") != "proof-scaffold"
        ):
            deps.append(match.group(0))
    return deps


def _collect_package(entry: Path, root: Path, dest: Path) -> list[dict[str, object]]:
    """A declaration file belongs to the hashed payload of a package directory."""
    edges = collect(entry, root, dest)
    path = root / FILENAME
    if read_specs(path):
        shutil.copyfile(path, dest / FILENAME)
    return edges


def install(args: argparse.Namespace) -> int:
    root = (args.root or Path.cwd()).resolve()
    parent = (root / args.target).resolve() if args.target else roots(root)[0]
    parent.mkdir(parents=True, exist_ok=True)
    source: str = args.source
    with TemporaryDirectory(dir=parent, prefix=".stage-") as temp:
        work = Path(temp)
        stage = work / "unit"
        stage.mkdir()
        folder = stage / "files"
        revision = "local"
        reqs: list[str] = []
        explicit: list[str] | None = None
        pins: dict[str, str] = {}
        suggested = ""
        entry = args.entry
        github = source.startswith(("github:", "https://github.com/"))
        if args.ref and not github:
            raise ValueError("--ref is for GitHub sources")
        local = root / source
        edges: list[dict[str, object]] | None = None
        if github or (local.exists() and local.suffix != ".whl"):
            if github:
                src = work / "checkout"
                source, revision = _github(source, src, args.ref)
            else:
                src = local
                source = "local:" + src.name
            if src.is_file():
                if entry:
                    raise ValueError(
                        "Use --entry only with a repository, wheel or directory"
                    )
                entry = src.name
                if src.suffix == ".mm":
                    edges = collect(src, src.parent, folder)
                else:
                    _copy(src, folder / src.name)
            else:
                if src.resolve() == parent:
                    raise ValueError("Install target must differ from source")
                project = read_project(src)
                if project is not None:
                    suggested = project.name
                    reqs = project.requires_dist
                    explicit = project.imports
                    if not entry or entry == project.entry:
                        entry = project.entry or entry
                        pins = project.pins
                if args.kind == "mm" or (entry and entry.endswith(".mm")):
                    chosen = _entry(src, entry, "mm")
                    entry = chosen.relative_to(src).as_posix()
                    edges = _collect_package(chosen, src, folder)
                else:
                    _copy(src, folder)
        else:
            if (
                not source.startswith("pypi:")
                and not local.exists()
                and local.suffix in (".mm", ".py", ".whl")
            ):
                raise FileNotFoundError(f"Local proof file not found: {local}")
            wheel = local.is_file() and local.suffix == ".whl"
            spec = str(local) if wheel else source.removeprefix("pypi:")
            suggested, revision, reqs = _wheel(spec, folder, args.index_url)
            source = "wheel:" + local.name if wheel else "pypi:" + suggested
            packaged = wheel_project(folder, suggested) if not entry else None
            if packaged:
                base, project = packaged
                chosen = _entry(base, project.entry, "mm")
                entry = chosen.relative_to(base).as_posix()
                explicit, pins = project.imports, project.pins
                # Peel off the distribution folder so source and wheel have
                # identical proof payloads, including relative include paths.
                trimmed = work / "closure"
                edges = _collect_package(chosen, base, trimmed)
                shutil.rmtree(folder)
                trimmed.rename(folder)
        file = _entry(folder, entry, args.kind)
        if file.suffix == ".mm" and edges is None:
            # Wheels and auto-detected directories use the same include closure.
            trimmed = work / "closure"
            edges = _collect_package(file, folder, trimmed)
            shutil.rmtree(folder)
            trimmed.rename(folder)
        tree = digest(folder)
        if args.sha256 and tree != args.sha256:
            raise ValueError("Payload SHA-256 mismatch")
        language: Literal["mm", "py"] = "mm" if file.suffix == ".mm" else "py"
        is_package = (
            language == "py"
            and file.parent != folder
            and (
                file.name in ("_build.py", "build.py")
                or (file.parent / "__init__.py").is_file()
            )
        )
        default = file.parent.name if is_package else file.stem
        name = validate_name(args.name or suggested or default)
        module = validate_name(file.parent.name if is_package else name)
        dependencies = (
            args.require
            if args.require is not None
            else (
                explicit
                if explicit is not None
                else _requires(reqs)
                if language == "py"
                else []
            )
        )
        deps = list(dict.fromkeys(validate_name(n) for n in dependencies))
        if not pins.keys() <= set(deps):
            raise ValueError("Cannot omit a pinned proof dependency")
        foundation = args.foundation or name.replace("_", "-") == "metamath-prelude"
        if name in deps or (foundation and deps):
            raise ValueError(
                "A unit cannot depend on itself and a foundation must have no dependencies"
            )
        manifest = Manifest(
            name,
            file.relative_to(folder).as_posix(),
            language,
            module,
            deps,
            foundation,
            source,
            revision,
            reqs,
            tree,
            edges or [],
            dependency_sha256=pins,
        )
        manifest.write(stage)
        directory = parent / name
        reused = False
        if directory.exists() or directory.is_symlink():
            if (
                not (directory / "unit.json").exists()
                or Manifest.read(directory) != manifest
            ):
                raise FileExistsError(
                    f"Different unit already installed at {directory}. Choose a fresh target or --name."
                )
            reused = True
        else:
            stage.rename(directory)
    print(
        json.dumps(
            {
                "directory": str(directory),
                "SKFD_PATH": str(parent),
                "reused": reused,
                "pin_differences": pin_differences(manifest, []),
                **asdict(manifest),
            }
        )
    )
    return 0


def register(p: argparse.ArgumentParser) -> None:
    p.add_argument(
        "source",
        metavar="SOURCE",
        help="pypi:NAME[==VERSION], github:OWNER/REPO[@REF], .whl, .py, .mm or project directory",
    )
    p.add_argument(
        "-t",
        "--target",
        "--path",
        type=Path,
        help="Unit directory root (first SKFD_PATH or .skfd-packages)",
    )
    p.add_argument("--kind", choices=["mm", "py"])
    p.add_argument(
        "--entry", help="Proof file or build module relative to the source tree"
    )
    p.add_argument("--name", help="Logical name for this proof unit")
    p.add_argument(
        "--require",
        action="append",
        metavar="UNIT",
        help="Explicit proof dependencies, repeatable, replaces inferred names",
    )
    p.add_argument(
        "--foundation",
        action="store_true",
        help="Allow exported top-level floating hypotheses to be ambient",
    )
    p.add_argument("--ref", help="GitHub branch, tag or commit")
    p.add_argument("--index-url", help="Alternative Python simple index")
    p.add_argument("--sha256", help="Expected installed payload digest")
    p.set_defaults(func=install)
