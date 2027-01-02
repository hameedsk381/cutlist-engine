"""The landing page must work under the site's security policy, from the files in the repository."""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
FRONTEND = ROOT / "frontend"
PAGE = (FRONTEND / "index.html").read_text(encoding="utf-8")
LANDING = (FRONTEND / "src" / "components" / "LandingView.tsx").read_text(encoding="utf-8")
LOADER = (FRONTEND / "public" / "landing.js").read_text(encoding="utf-8")


def _needed() -> set[str]:
    """Every file of our own that the page names, plus the kit's moments and the diagram's icons."""
    found = set(re.findall(r"""['"]/((?:assets/[\w./-]+|[\w-]+)\.(?:css|js|svg|jpg))['"]""", PAGE + LANDING + LOADER))
    found |= {f"assets/moments/{m}/moment.{ext}" for m in re.findall(r'data-moment="([\w-]+)"', LANDING) for ext in ("js", "css")}
    found |= {f"assets/icons/ui-{name}.svg" for name in re.findall(r"icon: 'ui:([\w-]+)'", LANDING)}
    return found | {"assets/ui/ui.js", "assets/moments/lib.js"}


def test_no_script_that_the_security_policy_would_block():
    scripts = re.findall(r"<script([^>]*)>(.*?)</script>", PAGE, re.S)
    assert scripts and all("src=" in attrs and not body.strip() for attrs, body in scripts)
    for path in (FRONTEND / "src").rglob("*.ts*"):
        assert not re.search(r"new Function\(|(?<![.\w])eval\(", path.read_text(encoding="utf-8")), path


def test_every_file_the_landing_page_loads_is_in_the_repository():
    needed = _needed()
    assert {"boot.js", "landing.js", "app.css", "assets/system.js", "assets/icons/ui-box.svg"} <= needed
    missing = [f for f in needed if not (FRONTEND / "public" / f).is_file()]
    assert not missing
    # A file that git ignores works here and is missing after a deploy.
    try:
        asked = subprocess.run(["git", "check-ignore", "--no-index", *(f"frontend/public/{f}" for f in sorted(needed))],
                               cwd=ROOT, capture_output=True, text=True, timeout=30)
    except FileNotFoundError:
        pytest.skip("git is not installed")
    assert asked.stdout == ""
