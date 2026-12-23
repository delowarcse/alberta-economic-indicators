"""Entry point for Streamlit Community Cloud: the dashboard on the committed Alberta results."""

import os
import runpy
from pathlib import Path

os.environ.setdefault("ECON_OUTPUTS", str(Path(__file__).parent / "outputs" / "alberta"))
runpy.run_path(str(Path(__file__).parent / "src" / "econind" / "app.py"), run_name="__main__")
