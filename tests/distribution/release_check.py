"""Fail closed on version drift, unexpected artifacts or a host-only native build."""

from __future__ import annotations

import argparse
import csv
import io
from hashlib import sha256
from base64 import urlsafe_b64encode
import re
import subprocess
import sys
import tempfile
import tomllib
from email.parser import BytesParser
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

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


def _platform_path(native: Path) -> Path:
    return native.with_name(
        native.name.replace("proof_scaffold_native-", "proof_scaffold-", 1)
    )


def _members(native: Path, release: str) -> dict[str, bytes]:
    """Preserve the tested core and insert just the tested PyO3 module and its SBOM."""
    target = check_wheel(native, release)
    dist = f"proof_scaffold-{release}"
    info = f"{dist}.dist-info"
    record = f"{info}/RECORD"
    with ZipFile(native.with_name(f"{dist}-py3-none-any.whl")) as core:
        files = {n: core.read(n) for n in core.namelist()}
        meta = BytesParser().parsebytes(files[f"{info}/METADATA"])
        wheel = BytesParser().parsebytes(files[f"{info}/WHEEL"])
        if (
            len(files) != len(core.namelist())
            or meta["Name"] != "proof-scaffold"
            or meta["Version"] != release
            or wheel["Root-Is-Purelib"] != "true"
            or wheel.get_all("Tag") != ["py3-none-any"]
            or "skfd/__init__.py" not in files
            or any(
                n.endswith((".so", ".pyd", "/RECORD.jws", "/RECORD.p7s")) for n in files
            )
        ):
            raise ValueError("Unexpected core wheel content")
    del files[record]
    tag = native.stem.removeprefix(f"proof_scaffold_native-{release}-cp311-abi3-")
    files[f"{info}/WHEEL"] = (
        "Wheel-Version: 1.0\nGenerator: ProofScaffold\nRoot-Is-Purelib: false\n"
        + "".join(f"Tag: cp311-abi3-{p}\n" for p in tag.split("."))
    ).encode()
    suffix = "pyd" if target == PLATFORMS["win32"] else "abi3.so"
    name = f"skfd_rpn_experiment.{suffix}"
    prefix = f"proof_scaffold_native-{release}.dist-info/"
    with ZipFile(native) as extension:
        files[f"skfd/{name}"] = extension.read(f"proof_scaffold_native/{name}")
        for member in extension.namelist():
            if member.startswith(prefix + "sboms/"):
                files[f"{info}/{member.removeprefix(prefix)}"] = extension.read(member)
    rows = io.StringIO(newline="")
    writer = csv.writer(rows)
    for path, data in sorted(files.items()):
        digest = urlsafe_b64encode(sha256(data).digest()).rstrip(b"=").decode("ascii")
        writer.writerow((path, "sha256=" + digest, len(data)))
    writer.writerow((record, "", ""))
    files[record] = rows.getvalue().encode("utf-8")
    return files


def bundle(native: Path, release: str) -> Path:
    files = _members(native, release)
    dest = _platform_path(native)
    with ZipFile(dest, "x") as out:
        for name, data in files.items():
            out.writestr(ZipInfo(name), data, compress_type=ZIP_DEFLATED)
    return dest


def check_set(directory: Path, release: str) -> None:
    wheels = list(directory.glob("proof_scaffold_native-*.whl"))
    targets = [check_wheel(wheel, release) for wheel in wheels]
    if sorted(targets) != sorted(PLATFORMS.values()):
        raise ValueError("Expected one wheel per supported native platform")
    expected = {
        f"proof_scaffold-{release}-py3-none-any.whl",
        f"proof_scaffold-{release}.tar.gz",
        *(wheel.name for wheel in wheels),
        *(_platform_path(wheel).name for wheel in wheels),
    }
    if {p.name for p in directory.iterdir()} != expected:
        raise ValueError(
            "Expected only universal wheel, core sdist and three platform pairs"
        )
    for wheel in wheels:
        expected_files = _members(wheel, release)
        with ZipFile(_platform_path(wheel)) as packed:
            if (
                len(packed.namelist()) != len(expected_files)
                or {n: packed.read(n) for n in packed.namelist()} != expected_files
            ):
                raise ValueError(f"Platform wheel content mismatch for {wheel.name}")


def check_selection(directory: Path, release: str) -> None:
    """Ask pip to choose files for foreign targets without executing their code."""
    portable = f"proof_scaffold-{release}-py3-none-any.whl"
    cases = {
        check_wheel(w, release): _platform_path(w).name
        for w in directory.glob("proof_scaffold_native-*.whl")
    }
    for platform in (
        "macosx_11_0_x86_64",
        "manylinux_2_17_aarch64",
        "musllinux_1_2_x86_64",
        "win_arm64",
    ):
        cases[platform] = portable
    for target, expected in sorted(cases.items()):
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "pip",
                    "--isolated",
                    "download",
                    "--quiet",
                    "--no-index",
                    "--disable-pip-version-check",
                    "--no-cache-dir",
                    "--only-binary=:all:",
                    "--no-deps",
                    "--find-links",
                    str(directory.resolve()),
                    "--dest",
                    tmp,
                    "--platform",
                    target,
                    "--python-version",
                    "3.11",
                    "--implementation",
                    "cp",
                    "--abi",
                    "abi3",
                    f"proof-scaffold=={release}",
                ],
                check=True,
            )
            if [p.name for p in Path(tmp).iterdir()] != [expected]:
                raise ValueError(f"Unexpected wheel for {target}, expected {expected}")
            print(target, expected)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    request = parser.add_mutually_exclusive_group()
    request.add_argument("--tag")
    request.add_argument("--request", type=Path)
    parser.add_argument("--native-dir", type=Path)
    parser.add_argument("--bundle", type=Path)
    parser.add_argument("--dist", type=Path)
    args = parser.parse_args()
    v = version(ROOT)
    tag = requested_tag(args.request) if args.request else args.tag
    if tag is not None and tag != f"v{v}":
        parser.error(f"Expected v{v}, got {tag!r}")
    if args.native_dir:
        check_native(args.native_dir, v)
    if args.bundle:
        check_native(args.bundle, v)
        print(bundle(next(args.bundle.glob("proof_scaffold_native-*.whl")), v))
    if args.dist:
        check_set(args.dist, v)
        check_selection(args.dist, v)
    print(v)
