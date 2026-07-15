# dataset_builder_v2.py
#
# v2 uses the same dataset format as v1 (dataset.txt with SAMPLE blocks)
# but supports per-sample font tags (e.g. [GORKHAPATRA], [NAYANEPAL]).
#
# For building/editing datasets, use the v1 dataset builder:
#   v1_preeti_baseline/dataset_builder_v1.py
#
# The v2 evaluation harness (evaluate.py) reads dataset.txt directly
# and auto-detects the font tag for each sample. No separate v2 builder
# was needed — the dataset format is identical except for the font tag.
