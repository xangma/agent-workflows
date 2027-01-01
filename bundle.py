"""Rebuild a deterministic offline archive from the reviewed source and release pins."""
import argparse
import hashlib
from pathlib import Path
import zipfile

from setup import CLI_FILES, MANIFEST, PACKAGES, ROOT, read_package


SOURCES = ("README.md", "docs/workflow.svg", "AGENTS.md", "GUIDE.md", "LICENSE",
           "manifest.json", *CLI_FILES,
           "skills/agent-workflows/SKILL.md", "bundle.py", "tests/test_setup.py",
           "tests/test_status.py", "tests/test_init.py", "tests/check_rules.py")


def build(destination):
    base = "agent-workflows-" + MANIFEST["version"]
    files = {item: (ROOT / item).read_bytes() for item in SOURCES}
    for name, spec in PACKAGES.items():
        files["packages/" + spec["root"] + ".zip"] = read_package(name)
    destination.mkdir(parents=True, exist_ok=True)
    archive = destination / (base + ".zip")
    with zipfile.ZipFile(archive, "x") as z:
        for path, data in sorted(files.items()):
            info = zipfile.ZipInfo(base + "/" + path)
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            z.writestr(info, data)
    checksum = hashlib.sha256(archive.read_bytes()).hexdigest()
    with (destination / "SHA256SUMS").open("x", encoding="ascii", newline="\n") as f:
        f.write(f"{checksum}  {archive.name}\n")
    print(archive, checksum)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    build(parser.parse_args().destination)
