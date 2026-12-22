"""Fail closed on version drift, unexpected artifacts or a host-only native build."""

from __future__ import annotations

import argparse
import re
import sys
import tomllib
from email.parser import BytesParser
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]


def requested_tag(marker: Path) -> str:
    lines = [
        line
        for line in marker.read_text(encoding="utf-8").splitlines()
        if line and not line.startswith("#")
    ]
    if len(lines) != 1:
        raise ValueError("Expected exactly one release tag")
    return lines[0]


def version(root: Path) -> str:
    native = root / "benchmarks/project030/native"
    project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))[
        "project"
    ]
    release = str(project["version"])
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", release):
        raise ValueError("Expected a stable X.Y.Z release")
    if project["optional-dependencies"]["native"] != [
        f"proof-scaffold-native=={release}"
    ]:
        raise ValueError("The native extra must pin this exact release")
    for manifest, key in [("pyproject.toml", "project"), ("Cargo.toml", "package")]:
        if (
            tomllib.loads((native / manifest).read_text(encoding="utf-8"))[key][
                "version"
            ]
            != release
        ):
            raise ValueError(f"Version mismatch in {native / manifest}")
    return release


PLATFORMS = {
    "linux": "manylinux_2_17_x86_64",
    "darwin": "macosx_11_0_arm64",
    "win32": "win_amd64",
}


def check_wheel(wheel: Path, release: str) -> str:
    prefix = f"proof_scaffold_native-{release}-cp311-abi3-"
    platforms = wheel.stem.removeprefix(prefix).split(".")
    targets = set(platforms) & set(PLATFORMS.values())
    if not wheel.name.startswith(prefix) or len(targets) != 1:
        raise ValueError(f"Unexpected ABI or platform in {wheel.name}")
    target = targets.pop()
    allowed = {target}
    if target == PLATFORMS["linux"]:
        allowed.add("manylinux2014_x86_64")
    if set(platforms) - allowed or len(platforms) != len(set(platforms)):
        raise ValueError("Unexpected secondary wheel tag")
    info = f"proof_scaffold_native-{release}.dist-info"
    with ZipFile(wheel) as archive:
        meta = BytesParser().parsebytes(archive.read(f"{info}/METADATA"))
        tags = BytesParser().parsebytes(archive.read(f"{info}/WHEEL")).get_all("Tag")
        if meta["Name"] != "proof-scaffold-native" or meta["Version"] != release:
            raise ValueError("Incorrect native package metadata")
        if not tags or set(tags) != {f"cp311-abi3-{p}" for p in platforms}:
            raise ValueError("Wheel tags disagree with the filename")
        suffix = "pyd" if target == PLATFORMS["win32"] else "abi3.so"
        if (
            f"proof_scaffold_native/skfd_rpn_experiment.{suffix}"
            not in archive.namelist()
        ):
            raise ValueError("Missing abi3 extension")
    return target


def check_native(directory: Path, release: str) -> None:
    wheels = list(directory.glob("proof_scaffold_native-*.whl"))
    if len(wheels) != 1 or check_wheel(wheels[0], release) != PLATFORMS[sys.platform]:
        raise ValueError("Expected exactly one native wheel matching this builder")


def check_set(directory: Path, release: str) -> None:
    wheels = list(directory.glob("proof_scaffold_native-*.whl"))
    targets = [check_wheel(wheel, release) for wheel in wheels]
    if sorted(targets) != sorted(PLATFORMS.values()):
        raise ValueError("Expected one wheel per supported native platform")
    expected = {
        f"proof_scaffold-{release}-py3-none-any.whl",
        f"proof_scaffold-{release}.tar.gz",
        *(wheel.name for wheel in wheels),
    }
    if {p.name for p in directory.iterdir()} != expected:
        raise ValueError("Expected only core wheel, core sdist and native wheels")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    request = parser.add_mutually_exclusive_group()
    request.add_argument("--tag")
    request.add_argument("--request", type=Path)
    parser.add_argument("--native-dir", type=Path)
    parser.add_argument("--dist", type=Path)
    args = parser.parse_args()
    v = version(ROOT)
    tag = requested_tag(args.request) if args.request else args.tag
    if tag is not None and tag != f"v{v}":
        parser.error(f"Expected v{v}, got {tag!r}")
    if args.native_dir:
        check_native(args.native_dir, v)
    if args.dist:
        check_set(args.dist, v)
    print(v)
