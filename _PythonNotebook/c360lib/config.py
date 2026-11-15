"""Shared constants: paths, cutoffs, seed, palette."""
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]          # project root
NB = ROOT / "_PythonNotebook"
DATA = NB / "_Data"                                 # parquet layers built by 01_data_preparation
OUTPUTS = NB / "outputs"                            # CSV exports for Power BI + per-notebook results
IMAGES = NB / "images"                              # NN_<name>.png
RAW = ROOT / "_Data" / "raw"
VALIDATION = ROOT / "_DaxValidation"

SEED = 42
CUTOFF = pd.Timestamp("2016-01-01")                 # default signature cutoff (plan Q3)
TRAIN_CUTOFF = pd.Timestamp("2014-01-01")           # out-of-time model: train
TEST_CUTOFF = pd.Timestamp("2015-01-01")            # out-of-time model: test
LAST_DATA = pd.Timestamp("2016-09-20")
TARGET_DAYS = 365

# Okabe-Ito colour-blind-safe palette; red reserved for alerts
PALETTE = ["#0072B2", "#E69F00", "#009E73", "#CC79A7", "#56B4E9", "#D55E00", "#F0E442", "#000000"]
ALERT = "#E60000"
GOOD = "#007C92"
GREY = "#4A4D4E"
LIGHT = "#BEBEBE"

for p in (DATA, OUTPUTS, IMAGES):
    p.mkdir(parents=True, exist_ok=True)
