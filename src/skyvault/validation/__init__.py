"""Historical validation = the models replay history and say how wrong they are.

Important:
data/validation/criteria.json registers, before any result exists, each
case: the dataset, the train / test split, the harness that turns a record
into a run, the metrics with their naive baselines and standards, and the
parameters a calibration may touch. run_case measures one case on one
split; the committed data/validation/report.json is what the last full run
found, and acceptance reads it (a test reruns part of it to keep it fresh).
A case that misses a standard is "not_validated": nothing may describe that
model as validated against history.
"""

from .run import CRITERIA, REPORT, load_criteria, load_report, run_case, verdicts

__all__ = ["CRITERIA", "REPORT", "load_criteria", "load_report", "run_case", "verdicts"]
