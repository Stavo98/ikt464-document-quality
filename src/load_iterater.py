from datasets import load_dataset

from .config import DATASET_ID
from .map_labels import pair_from_row


def load_pairs(split: str = "train"):
    ds = load_dataset(DATASET_ID, split=split)
    return [pair_from_row(row, split=split) for row in ds]


def iter_pairs(split: str = "train"):
    ds = load_dataset(DATASET_ID, split=split)
    for row in ds:
        yield pair_from_row(row, split=split)
