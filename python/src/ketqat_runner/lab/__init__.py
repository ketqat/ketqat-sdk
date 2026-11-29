"""KetQat Lab: run several candidates under identical conditions, choose from what was measured,
and continue from the saved experiment.

    from ketqat_runner import lab

    first = lab.create_experiment({"qubits": 4, "max_error": 0.01})
    first["selection"]["recommended"]        # order, steps, infidelity, gate counts
    second = lab.branch_experiment(first["experimentId"], {"max_error": 0.001})
    second["comparisonWithParent"]["difference"]

Experiments are saved under ``$KETQAT_HOME/lab/experiments`` and run entirely on
this machine: no account, no network, no hardware. The same functions sit
behind ``ketqat lab ...`` and the opt-in Lab tools of ``ketqat-mcp --lab``.
"""

from __future__ import annotations

from .experiment import (
    CHANGEABLE_FIELDS,
    DEFAULT_SPEC,
    KIND,
    LAB_IMPLEMENTATION_VERSION,
    REPRODUCTION_TOLERANCE,
    LabMeasurementError,
    LabSpecError,
    branch_experiment,
    create_experiment,
    normalize_spec,
    reproduce_experiment,
)
from .export import build_report, export_experiment
from .selection import select
from .store import (
    EXPERIMENT_SCHEMA,
    LabStoreError,
    list_experiments,
    load_experiment,
    read_experiment_file,
)

__all__ = [
    "CHANGEABLE_FIELDS",
    "DEFAULT_SPEC",
    "EXPERIMENT_SCHEMA",
    "KIND",
    "LAB_IMPLEMENTATION_VERSION",
    "LabMeasurementError",
    "LabSpecError",
    "LabStoreError",
    "REPRODUCTION_TOLERANCE",
    "branch_experiment",
    "build_report",
    "create_experiment",
    "export_experiment",
    "list_experiments",
    "load_experiment",
    "normalize_spec",
    "read_experiment_file",
    "reproduce_experiment",
    "select",
]
