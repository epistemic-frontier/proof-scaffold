"""Exercise the combined release gate without cross-compiling test binaries."""

from pathlib import Path
from zipfile import ZipFile

import pytest

from tests.distribution.release_check import (
    PLATFORMS,
    ROOT,
    bundle,
    check_set,
    check_wheel,
    version,
)

RELEASE = "1.2.3"


def wheel(directory: Path, tag: str, *, metadata_tag: str | None = None) -> Path:
    dist = f"proof_scaffold_native-{RELEASE}"
    target = directory / f"{dist}-cp311-abi3-{tag}.whl"
    with ZipFile(target, "w") as f:
        f.writestr(
            f"{dist}.dist-info/METADATA",
            f"Name: proof-scaffold-native\nVersion: {RELEASE}\n",
        )
        f.writestr(
            f"{dist}.dist-info/WHEEL",
            "Wheel-Version: 1.0\nRoot-Is-Purelib: false\n"
            + "".join(
                f"Tag: cp311-abi3-{part}\n" for part in (metadata_tag or tag).split(".")
            ),
        )
        suffix = "pyd" if tag == "win_amd64" else "abi3.so"
        f.writestr(f"proof_scaffold_native/skfd_rpn_experiment.{suffix}", tag.encode())
    return target


def pure(directory: Path) -> Path:
    dist = f"proof_scaffold-{RELEASE}"
    path = directory / f"{dist}-py3-none-any.whl"
    with ZipFile(path, "w") as f:
        f.writestr(
            f"{dist}.dist-info/METADATA", f"Name: proof-scaffold\nVersion: {RELEASE}\n"
        )
        f.writestr(
            f"{dist}.dist-info/WHEEL",
            "Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
        )
        f.writestr(f"{dist}.dist-info/RECORD", "")
        f.writestr("skfd/__init__.py", b"# marker")
    return path


def test_release_set(tmp_path: Path) -> None:
    pure(tmp_path)
    (tmp_path / f"proof_scaffold-{RELEASE}.tar.gz").touch()
    wheel(tmp_path, "manylinux2014_x86_64.manylinux_2_17_x86_64")
    wheel(tmp_path, "macosx_11_0_arm64")
    with pytest.raises(ValueError, match="one wheel"):
        check_set(tmp_path, RELEASE)
    wheel(tmp_path, "win_amd64")
    with pytest.raises(ValueError, match="Expected only"):
        check_set(tmp_path, RELEASE)
    for native in tmp_path.glob("proof_scaffold_native-*.whl"):
        bundle(native, RELEASE)
    check_set(tmp_path, RELEASE)
    extra = wheel(tmp_path, PLATFORMS["linux"])
    with pytest.raises(ValueError, match="one wheel"):
        check_set(tmp_path, RELEASE)
    extra.unlink()
    (tmp_path / "stale.tar.gz").touch()
    with pytest.raises(ValueError, match="Expected only"):
        check_set(tmp_path, RELEASE)


@pytest.mark.parametrize(
    "tag", ["linux_x86_64", "macosx_11_0_x86_64", "win32", "win_amd64.linux_x86_64"]
)
def test_reject_wrong_target(tmp_path: Path, tag: str) -> None:
    with pytest.raises(ValueError):
        check_wheel(wheel(tmp_path, tag), RELEASE)


def test_reject_relabelled_wheel(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="tags disagree"):
        check_wheel(wheel(tmp_path, "win_amd64", metadata_tag="win32"), RELEASE)


def test_version_alignment(tmp_path: Path) -> None:
    assert version(ROOT)
    src = Path("benchmarks/project030/native")
    (tmp_path / src).mkdir(parents=True)
    for path in (Path("pyproject.toml"), src / "pyproject.toml", src / "Cargo.toml"):
        (tmp_path / path).write_bytes((ROOT / path).read_bytes())
    (tmp_path / src / "Cargo.toml").write_text('[package]\nversion = "0.0.0"\n')
    with pytest.raises(ValueError, match="Version mismatch"):
        version(tmp_path)


def test_release_requests(tmp_path: Path) -> None:
    from tests.distribution.release_check import requested_tag

    marker = tmp_path / "release-version"
    marker.write_text("v1.2.3\n# Retry after correcting the build before tagging.\n")
    assert requested_tag(marker) == "v1.2.3"
    for bad in ["# no version", "v1.2.3\nv1.2.4", "v1.2.3\nunexpected"]:
        marker.write_text(bad)
        with pytest.raises(ValueError):
            requested_tag(marker)


def test_payload_bound_to_both_inputs(tmp_path: Path) -> None:
    pure(tmp_path)
    (tmp_path / f"proof_scaffold-{RELEASE}.tar.gz").touch()
    output = {}
    for key, platform in PLATFORMS.items():
        original = wheel(tmp_path, platform)
        result = bundle(original, RELEASE)
        output[key] = result
        with ZipFile(result) as f:
            assert f.read("skfd/__init__.py") == b"# marker"
            assert not any(n.startswith("proof_scaffold_native/") for n in f.namelist())
            assert (
                f.read(next(n for n in f.namelist() if n.endswith((".so", ".pyd"))))
                == platform.encode()
            )
        with pytest.raises(FileExistsError):
            bundle(original, RELEASE)
    check_set(tmp_path, RELEASE)
    output["linux"].write_bytes(output["darwin"].read_bytes())
    with pytest.raises(ValueError, match="content"):
        check_set(tmp_path, RELEASE)
