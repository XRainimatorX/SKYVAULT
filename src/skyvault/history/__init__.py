"""Historical records = real data SKYVAULT reads, each with where it came from.

Important:
Formal Spec sections 3.2 and 11.3: a historical record is a source of
scenario data like any other, and it has to say where it came from. Each
dataset lives in data/historical/<dataset_id>/ as three files:

dataset.json      what it is: title, licence, where and when it was taken,
                  the file it was reduced to, that file's sha256 and size
provenance.json   the section 11.3 data_provenance of the dataset
<records file>    the reduced records (CSV), small enough to commit

The raw downloads are not in the repository: scripts/data/ fetches them
into data/raw/ (ignored) and reduces them with the pure functions in
history.extract. Nothing here touches the network.
"""

from .registry import (
    DATASETS,
    HISTORICAL,
    dataset_problems,
    list_datasets,
    load,
    provenance_source,
)

__all__ = [
    "DATASETS",
    "HISTORICAL",
    "dataset_problems",
    "list_datasets",
    "load",
    "provenance_source",
]
