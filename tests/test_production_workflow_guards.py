"""Protect the production branch from manual lab workflow dispatch."""
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("filename", ["update-korea.yml", "update-korea-backup.yml", "update-global.yml"])
def test_data_writers_only_run_on_main(filename):
    path = ROOT / ".github" / "workflows" / filename
    # BaseLoader avoids YAML 1.1 interpreting the GitHub Actions 'on' key as bool.
    workflow = yaml.load(path.read_text(encoding="utf-8-sig"), Loader=yaml.BaseLoader)
    assert workflow["on"]["push"]["branches"] == ["main"]
    assert workflow["permissions"]["contents"] == "write"
    assert workflow["concurrency"]["group"] == "market-data-update"
    assert workflow["concurrency"]["cancel-in-progress"] == "false"
    assert len(workflow["jobs"]) == 1
    job = workflow["jobs"]["update"]
    assert job["if"] == "github.ref == 'refs/heads/main'"
    steps = job["steps"]
    smoke = next(i for i, step in enumerate(steps)
                 if "python -m src.production_smoke" in step.get("run", ""))
    pushes = [i for i, step in enumerate(steps) if "git push" in step.get("run", "")]
    assert pushes and all(i > smoke for i in pushes)
    assert not any(step.get("continue-on-error") == "true" for step in steps[:smoke + 1])
