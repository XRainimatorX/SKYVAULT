"""Co-simulation = an external engineering model stepped together with the world.

Important:
Formal Spec sections 0 and 20 D, Definition I: SKYVAULT does not replace
CAD / CAE / FEA, it connects to them. FMI (Functional Mock-up Interface)
is the standard way to do that: a model exported as an FMU (FMI 2.0
co-simulation) is run with FMPy.

fmu.FmuModel       one running FMU instance: parameters in, step, outputs out
fmu.fmu_identity   name, FMI version, GUID and sha256 of an FMU file, for provenance
session            the FMU instances of one running world, keyed by entity

The world never reads the FMU directly: what the FMU computes enters the
world as an event, like every other change, so rebuild_world still holds
and a replay does not need the FMU.
"""

from .fmu import FMU_DIR, FmuModel, fmu_identity, fmu_path
from .session import CoSimulation, session_for

__all__ = [
    "FMU_DIR",
    "CoSimulation",
    "FmuModel",
    "fmu_identity",
    "fmu_path",
    "session_for",
]
