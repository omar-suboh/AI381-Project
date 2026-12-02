from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
MODEL_PATH = ROOT / "artifacts" / "model.joblib"

if not MODEL_PATH.exists():
    MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)

    subprocess.run(
        [sys.executable, "train_model.py", "--no-mlflow"],
        cwd=ROOT,
        check=True
    )