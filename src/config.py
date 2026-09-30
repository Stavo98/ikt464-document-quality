from pathlib import Path

DATASET_ID = "wanyu/IteraTeR_human_doc"

RE3_DIR = Path(__file__).resolve().parents[1] / "dataset" / "Re3-Sci_v1"

SPLITS = ("train", "validation", "test")

INTENT_TO_QUALITY = {
    "clarity": "fixed",
    "fluency": "fixed",
    "coherence": "fixed",
    "style": "fixed",
    "meaning-changed": "mixed",
    "other": "no_quality_change",
}

QUALITY_LABELS = (
    "fixed",
    "introduced",
    "mixed",
    "no_quality_change",
)
