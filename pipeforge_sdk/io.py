"""Artifact I/O helpers for transform functions.

All functions resolve artifact references using the runtime context injected
by the platform (PIPEFORGE_ARTIFACT_BACKEND, PIPEFORGE_ARTIFACT_BASE,
PIPEFORGE_RUN_ID). Transforms should use these instead of opening paths
directly so they remain portable across artifact backends.
"""
from __future__ import annotations

import os
from pathlib import Path
from urllib.parse import urlparse

_BACKEND = os.environ.get("PIPEFORGE_ARTIFACT_BACKEND", "file")
_BASE = os.environ.get("PIPEFORGE_ARTIFACT_BASE", "/tmp/pipeforge-artifacts")
_RUN_ID = os.environ.get("PIPEFORGE_RUN_ID", "local")


def _resolve_ref(ref: str) -> str:
    """Returns a local filesystem path for the given artifact reference.

    For 'file' backend: strips the scheme and returns the path directly.
    For 's3' backend: downloads to a temp path and returns it.
    Other backends raise NotImplementedError until implemented.
    """
    parsed = urlparse(ref)
    if parsed.scheme in ("", "file"):
        return parsed.path or ref
    if parsed.scheme == "s3":
        return _s3_download(ref)
    raise NotImplementedError(f"Artifact backend '{parsed.scheme}' not yet supported")


def _make_output_ref(name: str, ext: str) -> tuple[str, str]:
    """Returns (artifact_ref, local_path) for a new output artifact."""
    if _BACKEND == "file":
        local_dir = Path(_BASE) / _RUN_ID
        local_dir.mkdir(parents=True, exist_ok=True)
        local_path = str(local_dir / f"{name}{ext}")
        return f"file://{local_path}", local_path
    if _BACKEND == "s3":
        key = f"{_RUN_ID}/{name}{ext}"
        local_path = f"/tmp/pipeforge/{_RUN_ID}/{name}{ext}"
        Path(local_path).parent.mkdir(parents=True, exist_ok=True)
        ref = f"s3://{os.environ['PIPEFORGE_ARTIFACT_BASE']}/{key}"
        return ref, local_path
    raise NotImplementedError(f"Artifact backend '{_BACKEND}' not yet supported")


def _s3_download(ref: str) -> str:
    import boto3
    parsed = urlparse(ref)
    bucket, key = parsed.netloc, parsed.path.lstrip("/")
    local_path = f"/tmp/pipeforge/{_RUN_ID}/{Path(key).name}"
    Path(local_path).parent.mkdir(parents=True, exist_ok=True)
    boto3.client("s3").download_file(bucket, key, local_path)
    return local_path


def read_parquet(ref: str):
    """Read a Parquet artifact reference into a pandas DataFrame."""
    import pandas as pd
    return pd.read_parquet(_resolve_ref(ref))


def write_parquet(df, name: str) -> str:
    """Write a DataFrame to a Parquet artifact. Returns the artifact reference."""
    artifact_ref, local_path = _make_output_ref(name, ".parquet")
    df.to_parquet(local_path, index=False)
    if _BACKEND == "s3":
        _s3_upload(local_path, artifact_ref)
    return artifact_ref


def read_csv(ref: str):
    """Read a CSV artifact reference into a pandas DataFrame."""
    import pandas as pd
    return pd.read_csv(_resolve_ref(ref))


def write_csv(df, name: str) -> str:
    """Write a DataFrame to a CSV artifact. Returns the artifact reference."""
    artifact_ref, local_path = _make_output_ref(name, ".csv")
    df.to_csv(local_path, index=False)
    if _BACKEND == "s3":
        _s3_upload(local_path, artifact_ref)
    return artifact_ref


def _s3_upload(local_path: str, ref: str) -> None:
    import boto3
    parsed = urlparse(ref)
    bucket, key = parsed.netloc, parsed.path.lstrip("/")
    boto3.client("s3").upload_file(local_path, bucket, key)
