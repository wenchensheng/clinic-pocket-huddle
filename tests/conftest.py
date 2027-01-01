import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


@pytest.fixture(scope="session", autouse=True)
def built_pipeline():
    """Build the database, model and app JSON once if they are missing (no notebook)."""
    if not (ROOT / "data" / "processed" / "huddle.db").exists() or not (ROOT / "reports" / "model_metrics.json").exists():
        import db
        import export
        import generate
        import model

        generate.main()
        db.build()
        model.run()
        export.main()
    return ROOT
