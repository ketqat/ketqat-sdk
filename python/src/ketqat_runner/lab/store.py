"""Lab experiment records (`ketqat.lab.experiment/v1`) under ``$KETQAT_HOME/lab``.

    $KETQAT_HOME/lab/experiments/<experiment-id>/experiment.json
    $KETQAT_HOME/lab/experiments/<experiment-id>/exports/...

An experiment record is the user's own file on their own machine, beside the
catalog run records it refers to. Nothing here sends it anywhere and nothing
deletes it.

While an experiment is running its record is rewritten, atomically, after every
candidate, so a run that is interrupted leaves a readable record that says which
candidates finished. Once a record reaches a final status it is never written
again: a follow-up experiment is a new record that names its parent.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import socket
from datetime import datetime
from pathlib import Path
from typing import Any

from ..catalog.records import _write_atomically, ketqat_home

EXPERIMENT_SCHEMA = "ketqat.lab.experiment/v1"
EXPERIMENT_ID_PATTERN = re.compile(r"^lab-[0-9]{8}T[0-9]{6}Z-[0-9a-f]{8}$")
FINAL_STATUSES = frozenset({"complete", "partial", "failed"})
LATEST = "latest"


class LabStoreError(Exception):
    """An experiment record that could not be found, read or written."""


def lab_directory() -> Path:
    return ketqat_home() / "lab"


def experiments_directory() -> Path:
    return lab_directory() / "experiments"


def new_experiment_id(moment: datetime) -> str:
    return f"lab-{moment:%Y%m%dT%H%M%SZ}-{secrets.token_hex(4)}"


def experiment_directory(experiment_id: str) -> Path:
    if not isinstance(experiment_id, str) or not EXPERIMENT_ID_PATTERN.match(experiment_id):
        raise LabStoreError(
            f"{experiment_id!r} is not an experiment ID. They look like lab-20261129T120000Z-1a2b3c4d; "
            "`ketqat lab list` shows yours, and `latest` names the most recent one."
        )
    return experiments_directory() / experiment_id


def experiment_path(experiment_id: str) -> Path:
    return experiment_directory(experiment_id) / "experiment.json"


def runner_identity() -> dict[str, Any]:
    return {"pid": os.getpid(), "host": socket.gethostname()}


def write_experiment(record: dict[str, Any]) -> Path:
    """Write a record. A record already stored with a final status is never replaced."""
    path = experiment_path(record["experimentId"])
    if path.exists():
        try:
            stored = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise LabStoreError(f"{path} exists and cannot be read; refusing to overwrite it: {exc}") from exc
        if stored.get("status") in FINAL_STATUSES:
            raise LabStoreError(f"Experiment {record['experimentId']} is final; refusing to overwrite {path}.")
    _write_atomically(path, json.dumps(record, indent=2, sort_keys=True, ensure_ascii=False) + "\n")
    return path


def _process_is_alive(pid: Any) -> bool:
    if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def _with_observed_status(record: dict[str, Any]) -> dict[str, Any]:
    """Report a record left at ``running`` by a process that no longer exists as interrupted.

    The file is not modified; ``interrupted`` describes what is on disk. The
    candidates it lists as completed are complete and can be reused.
    """
    if record.get("status") != "running":
        return record
    runner = record.get("runner") or {}
    same_host = runner.get("host") == socket.gethostname()
    if same_host and _process_is_alive(runner.get("pid")):
        return record
    observed = dict(record)
    observed["status"] = "interrupted"
    observed["statusReason"] = (
        "The process that was running this experiment is gone and the record was never finalised. "
        "Candidates with status 'completed' were measured; the rest were not."
        if same_host
        else "The record was left running by a process on another host; treat it as interrupted."
    )
    return observed


def load_experiment(experiment_id: str) -> dict[str, Any]:
    """One experiment by ID, or the most recent one for ``latest``."""
    if experiment_id == LATEST:
        summaries = list_experiments()
        if not summaries:
            raise LabStoreError(f"No Lab experiments under {experiments_directory()} yet.")
        experiment_id = summaries[0]["experimentId"]
    path = experiment_path(experiment_id)
    if not path.is_file():
        raise LabStoreError(f"No Lab experiment {experiment_id} under {experiments_directory()}.")
    return read_experiment_file(path)


def read_experiment_file(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise LabStoreError(f"Could not read {path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise LabStoreError(f"{path} is not valid JSON: {exc}") from exc
    if not isinstance(data, dict) or data.get("schema") != EXPERIMENT_SCHEMA:
        found = data.get("schema") if isinstance(data, dict) else type(data).__name__
        raise LabStoreError(f"{path} is not a {EXPERIMENT_SCHEMA} record (found {found!r}).")
    return _with_observed_status(data)


def summarize(record: dict[str, Any]) -> dict[str, Any]:
    """The few fields needed to recognise an experiment in a list."""
    selection = record.get("selection") or {}
    recommended = selection.get("recommended")
    return {
        "experimentId": record["experimentId"],
        "kind": record.get("kind"),
        "createdAt": record.get("createdAt"),
        "status": record.get("status"),
        "outcome": selection.get("outcome"),
        "goal": (record.get("objective") or {}).get("goal"),
        "parentId": record.get("parentId"),
        "max_error": (record.get("objective") or {}).get("max_error"),
        "physics": record.get("physics"),
        "progress": record.get("progress"),
        "recommended": (
            {
                "order": recommended["order"],
                "steps": recommended["steps"],
                "infidelity": recommended["infidelity"],
                "total_gates": recommended["gate_counts"]["total"],
            }
            if recommended
            else None
        ),
    }


def list_experiments() -> list[dict[str, Any]]:
    """Summaries of every readable experiment, newest first. Unreadable entries are skipped, not deleted."""
    directory = experiments_directory()
    if not directory.is_dir():
        return []
    summaries = []
    for entry in directory.iterdir():
        if not EXPERIMENT_ID_PATTERN.match(entry.name):
            continue
        try:
            record = read_experiment_file(entry / "experiment.json")
        except LabStoreError:
            continue
        summaries.append(summarize(record))
    # IDs start with a UTC timestamp to the second; createdAt breaks ties within a second.
    summaries.sort(key=lambda summary: (summary.get("createdAt") or "", summary["experimentId"]), reverse=True)
    return summaries
