"""Run the dashboard headless on a results folder and fail on any error.

Every tab's code runs on each rerun, so one run covers them all. It then
changes the inputs that redraw charts and checks the page still renders.

    python scripts/app_smoke.py                 # outputs/alberta
    python scripts/app_smoke.py outputs/demo
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "src" / "econind" / "app.py"


def check(at: AppTest, step: str) -> None:
    if at.exception:
        for e in at.exception:
            print(f"{step}: {e.message}", file=sys.stderr)
        raise SystemExit(1)
    print(f"{step}: ok, {len(at.tabs)} tabs, {len(at.dataframe)} tables")


def main() -> None:
    os.environ["ECON_OUTPUTS"] = sys.argv[1] if len(sys.argv) > 1 else str(ROOT / "outputs" / "alberta")
    at = AppTest.from_file(str(APP), default_timeout=300)
    at.run()
    check(at, "first load")
    if len(at.tabs) != 7:
        raise SystemExit(f"expected 7 tabs, found {len(at.tabs)}")
    for name in at.selectbox[0].options:
        at.selectbox[0].set_value(name).run()
        check(at, f"indicator {name}")
    for metric in ("mase", "coverage"):
        at.radio[1].set_value(metric).run()
        check(at, f"score {metric}")
    at.radio[0].set_value("excluding_window").run()
    check(at, "excluding window")
    at.select_slider[0].set_value(12).run()
    check(at, "12-month horizon")


if __name__ == "__main__":
    main()
