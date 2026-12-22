"""Mac-only unit checks. No permissions, real meeting input or app launch."""

import subprocess
import sys
from pathlib import Path

import pytest


@pytest.mark.skipif(sys.platform != "darwin", reason="Requires the macOS frameworks")
@pytest.mark.parametrize("fixture,total", [("join-test", 15), ("create-test", 16)])
def test_join_controls(tmp_path, fixture, total):
    root = Path(__file__).resolve().parents[2]
    exe = tmp_path / fixture
    source = root / "scripts" / (fixture + ".m")
    if fixture == "create-test":
        # create.m already renames the embedded join entry point.
        # Give its own main a different name in the temporary test translation unit.
        native = (source.parent / "create.m").read_text()
        (tmp_path / "create.m").write_text(
            native.replace("int main(", "int create_fixture_entry(")
        )
        (tmp_path / source.name).write_text(source.read_text())
        source = tmp_path / source.name
    subprocess.run(
        [
            "xcrun",
            "clang",
            "-fobjc-arc",
            "-Wall",
            "-Werror",
            "-framework",
            "Cocoa",
            "-framework",
            "ApplicationServices",
            "-framework",
            "Security",
            "-I",
            str(root / "scripts"),
            str(source),
            "-o",
            str(exe),
        ],
        check=True,
        timeout=30,
    )
    result = subprocess.run([str(exe)], capture_output=True, check=True, timeout=10)
    assert result.stdout.count(b"PASS") == total
