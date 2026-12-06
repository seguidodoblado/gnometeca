"""debian/control y el DEBIAN/control que escribe build-deb.sh declaran lo mismo."""
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def _field(path: str, name: str) -> str:
    found = re.search(rf"^{name}: (.*)$", (ROOT / path).read_text(encoding="utf-8"), re.MULTILINE)
    return found.group(1).removeprefix("${misc:Depends}, ")


@pytest.mark.parametrize("name", ["Depends", "Recommends", "Suggests", "Replaces", "Conflicts",
                                  "Maintainer", "Homepage", "Description"])
def test_debian_control_matches_the_built_package(name):
    assert _field("debian/control", name) == _field("build-deb.sh", name)
