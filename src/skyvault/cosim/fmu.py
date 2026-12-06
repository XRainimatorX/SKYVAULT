"""Run an FMU (FMI 2.0 co-simulation) with FMPy."""

import hashlib
import shutil
from pathlib import Path
from typing import Any

FMU_DIR = Path(__file__).resolve().parents[3] / "data" / "fmu"


def fmu_path(name: str) -> Path:
    """data/fmu/<name>.fmu, or name itself when it is a path to an .fmu file."""
    candidate = Path(name)
    if candidate.suffix == ".fmu":
        return candidate
    return FMU_DIR / f"{name}.fmu"


def fmu_identity(path: Path) -> dict[str, Any]:
    """{model, fmi_version, guid, sha256, variables} of an FMU, without running it."""
    from fmpy import read_model_description

    description = read_model_description(str(path))
    return {
        "model": description.modelName,
        "fmi_version": description.fmiVersion,
        "guid": description.guid,
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "variables": [v.name for v in description.modelVariables],
    }


class FmuModel:
    """
    One instance of an FMU, from start to free.

    Important:
    parameters are set before initialisation; step(inputs, seconds) sets the
    inputs, advances the model by seconds and returns every output. Close
    it (or use it as a context manager): the FMU is unpacked into a
    temporary folder that close() removes.
    """

    def __init__(self, path: Path, parameters: dict[str, float] | None = None):
        from fmpy import extract, read_model_description
        from fmpy.fmi2 import FMU2Slave

        self.path = Path(path)
        description = read_model_description(str(self.path))
        if description.coSimulation is None:
            raise ValueError(f"{self.path.name} is not a co-simulation FMU")
        self._refs = {v.name: v.valueReference for v in description.modelVariables}
        self.outputs = [
            v.name for v in description.modelVariables if v.causality == "output"
        ]
        self.inputs = [
            v.name for v in description.modelVariables if v.causality == "input"
        ]
        self.parameters = [
            v.name for v in description.modelVariables if v.causality == "parameter"
        ]
        unknown = sorted(set(parameters or {}) - set(self.parameters))
        if unknown:
            raise ValueError(f"{self.path.name} has no parameters {unknown}")
        self._folder = extract(str(self.path))
        self._slave = FMU2Slave(
            guid=description.guid,
            unzipDirectory=self._folder,
            modelIdentifier=description.coSimulation.modelIdentifier,
            instanceName="skyvault",
        )
        self._slave.instantiate()
        self._slave.setupExperiment(startTime=0.0)
        self._slave.enterInitializationMode()
        for name, value in sorted((parameters or {}).items()):
            self._slave.setReal([self._refs[name]], [float(value)])
        self._slave.exitInitializationMode()
        self.time = 0.0
        self._open = True

    def read(self) -> dict[str, float]:
        """Every output now."""
        values = self._slave.getReal([self._refs[n] for n in self.outputs])
        return dict(zip(self.outputs, (float(v) for v in values), strict=True))

    def step(self, inputs: dict[str, float], seconds: float) -> dict[str, float]:
        """Set the inputs, advance by seconds, return every output."""
        unknown = sorted(set(inputs) - set(self.inputs))
        if unknown:
            raise ValueError(f"{self.path.name} has no inputs {unknown}")
        for name, value in sorted(inputs.items()):
            self._slave.setReal([self._refs[name]], [float(value)])
        self._slave.doStep(
            currentCommunicationPoint=self.time, communicationStepSize=float(seconds)
        )
        self.time += float(seconds)
        return self.read()

    def close(self) -> None:
        if self._open:
            self._open = False
            self._slave.terminate()
            self._slave.freeInstance()
            shutil.rmtree(self._folder, ignore_errors=True)

    def __enter__(self) -> "FmuModel":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()
