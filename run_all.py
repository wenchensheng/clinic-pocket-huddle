"""One-command build: synthetic data -> SQLite + SQL KPIs -> no-show model -> app JSON -> executed notebook.

Usage:  python run_all.py                  # everything
        python run_all.py --skip-notebook  # faster, no Jupyter kernel needed
Then:   python -m http.server -d docs 8000  and open http://localhost:8000 (or scripts/verify_app.py for screenshots)
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

import db
import export
import generate
import model


def execute_notebook(path: Path) -> None:
    import nbformat
    from nbclient import NotebookClient

    nb = nbformat.read(path, as_version=4)
    NotebookClient(nb, timeout=600, kernel_name="python3", resources={"metadata": {"path": str(path.parent)}}).execute()
    for cell in nb.cells:  # drop per-run timestamps so re-runs give clean diffs
        cell.get("metadata", {}).pop("execution", None)
    nbformat.write(nb, path)
    print(f"[notebook] executed {path.relative_to(ROOT)} (outputs and charts saved)")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--skip-notebook", action="store_true")
    args = ap.parse_args()
    t0 = time.perf_counter()
    generate.main()
    db.build()
    model.run()
    export.main()
    if not args.skip_notebook:
        execute_notebook(ROOT / "notebooks" / "model_evaluation.ipynb")
    print(f"[done] pipeline finished in {time.perf_counter() - t0:.1f}s. App files are in docs/.")


if __name__ == "__main__":
    main()
