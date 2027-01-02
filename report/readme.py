"""The summary in README.md, from the data of the site's default run.

Usage: uv run --group report python -m report.readme
Rewrites what is between <!-- summary:start --> and <!-- summary:end -->. The
sentences are the site's (report/text.py). tests/test_report.py fails when the
README is out of date; `just report` brings it up to date, together with the
site's data and the figures.
"""

from __future__ import annotations

import re
import sys

from report.data import ROOT
from report.site import default_run

README = ROOT / "README.md"


def render(text: str, data: dict) -> str:
    """The README with its summary up to date."""
    block = f"<!-- summary:start -->\n{''.join(data['text']['summary'])}\nMeasured on an {data['machine']['label']}, last updated on {data['text']['date']}.\n<!-- summary:end -->"
    text, n = re.subn(r"<!-- summary:start -->.*?<!-- summary:end -->", lambda _: block, text, flags=re.S)
    if n != 1:
        sys.exit(f"README.md needs exactly one <!-- summary:start --> ... <!-- summary:end -->, and has {n}")
    return text


def main() -> int:
    README.write_text(render(README.read_text(), default_run()))
    print("wrote README.md", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
