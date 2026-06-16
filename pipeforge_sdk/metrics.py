"""Metric emission for transform functions.

Metrics are written as JSON lines to stdout using a structured envelope that
the platform's metrics collector recognises. They are forwarded to Prometheus
and visible in the Grafana dashboard.
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone


def emit_metric(name: str, value: float, labels: dict[str, str] | None = None) -> None:
    """Emit a single gauge metric.

    Args:
        name:   Metric name (snake_case, e.g. 'row_count').
        value:  Numeric value.
        labels: Optional extra labels merged with the platform-injected ones.
    """
    base_labels = {
        "run_id": os.environ.get("PIPEFORGE_RUN_ID", "local"),
        "step_id": os.environ.get("PIPEFORGE_STEP_ID", "unknown"),
        "pipeline": os.environ.get("PIPEFORGE_PIPELINE", "unknown"),
    }
    if labels:
        base_labels.update(labels)

    record = {
        "__pipeforge_metric__": True,
        "ts": datetime.now(timezone.utc).isoformat(),
        "name": name,
        "value": value,
        "labels": base_labels,
    }
    print(json.dumps(record), file=sys.stdout, flush=True)
