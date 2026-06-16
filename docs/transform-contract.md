# Transform Contract

This document is the authoritative specification for user-authored transforms in PipeForge. Nothing should be built that depends on transform behavior until this is reviewed and locked.

---

## The Function Signature

A transform is a Python module that exposes exactly one function:

```python
def transform(inputs: dict[str, str]) -> dict[str, str]:
    ...
```

- `inputs` — maps each upstream edge name to an **artifact reference** (a URI string pointing to a file in object storage or the local artifact store)
- return value — maps each output edge name to a written artifact reference

### Example

```python
from pipeforge_sdk import read_parquet, write_parquet

def transform(inputs: dict[str, str]) -> dict[str, str]:
    df = read_parquet(inputs["raw_transactions"])
    df = df[df["amount"] > 0].dropna()
    out_ref = write_parquet(df, "cleaned_transactions")
    return {"cleaned": out_ref}
```

---

## Artifact References

Artifact references are opaque URI strings. The platform resolves them at runtime.

Examples:
- `s3://pipeforge-artifacts/runs/abc123/cleaned_transactions.parquet`
- `file:///var/pipeforge/artifacts/abc123/cleaned_transactions.parquet`

**Transforms must not assume anything about the URI scheme.** Use the helper library to read and write artifacts — never open paths directly. This keeps transforms decoupled from the artifact backend (local filesystem, S3, GCS, etc.).

### Why references, not in-memory data?

Passing artifact references rather than in-memory DataFrames means:
- Transforms are decoupled from data volume — a transform processing 100 GB works identically to one processing 100 rows
- Artifacts are persisted between steps, enabling replay and inspection of intermediate outputs
- No in-process serialization between steps; the workflow engine handles scheduling and ordering

---

## Dependencies

Dependencies are declared in a `requirements.txt` file **in the same directory as the transform module**:

```
pandas==2.2.1
scikit-learn==1.4.0
```

The build service reads this file and installs exactly these packages into the transform image. No implicit dependencies are provided beyond the helper library (see below). If a package is not listed, it will not be available at runtime.

The `pipeforge_sdk` package is always available and does not need to be listed.

---

## The Helper Library (`pipeforge_sdk`)

A thin, optional library. Transforms are free to ignore it and hand-roll I/O, but it is strongly encouraged for portability across artifact backends.

### I/O

```python
from pipeforge_sdk import read_parquet, write_parquet, read_csv, write_csv

# Read
df: pd.DataFrame = read_parquet(ref: str) -> pd.DataFrame
df: pd.DataFrame = read_csv(ref: str) -> pd.DataFrame

# Write — returns the artifact reference of the written file
out_ref: str = write_parquet(df: pd.DataFrame, name: str) -> str
out_ref: str = write_csv(df: pd.DataFrame, name: str) -> str
```

`name` is a logical name (e.g. `"cleaned_transactions"`). The SDK resolves it to a full artifact reference using the current run context injected by the platform at runtime.

### Logging

```python
from pipeforge_sdk import get_logger

log = get_logger(__name__)
log.info("rows after filter", extra={"row_count": len(df)})
```

Outputs structured JSON logs. The platform collects these and surfaces them in the run history UI.

### Metrics

```python
from pipeforge_sdk import emit_metric

emit_metric("row_count", len(df))
emit_metric("null_fraction", df.isnull().mean().mean())
```

Metrics are emitted to Prometheus and visible in the Grafana dashboard.

---

## Runtime Environment

The platform injects the following environment variables into each transform container:

| Variable | Description |
|---|---|
| `PIPEFORGE_RUN_ID` | Unique identifier for the current workflow run |
| `PIPEFORGE_STEP_ID` | Node ID of this transform in the IR |
| `PIPEFORGE_ARTIFACT_BACKEND` | URI scheme of the artifact store (e.g. `s3`, `file`) |
| `PIPEFORGE_ARTIFACT_BASE` | Base URI for artifact resolution in this run |

The SDK reads these automatically. Transforms should not read them directly.

---

## What Is Explicitly Out of Scope

- **Stateful transforms** — transforms must be pure functions of their inputs. No local state that persists between runs.
- **Side effects to external systems** — transforms should not write directly to databases, send HTTP requests, etc. That is what sink nodes are for.
- **Multi-file modules** — v1 supports a single `transform.py` + `requirements.txt`. Multi-file packages are a future extension.
- **Streaming** — inputs are batch artifact references. Streaming is a future extension.
- **GPU/accelerator declarations** — resource requests are a future extension; the default is CPU-only.

---

## File Layout Expected by the Build Service

```
my_transform/
├── transform.py       # required — must expose transform()
└── requirements.txt   # required — may be empty
```

Any other files in the directory are included in the image but the platform makes no guarantees about them.

---

## Versioning

The build service hashes the contents of `transform.py` and `requirements.txt` to produce the image tag. Two transforms with identical files will always produce the same image digest. This means:

- Editing a transform produces a new image and a new IR version
- Reverting a transform to a previous version reproduces the previous image exactly
- Replay of any historical run is guaranteed if the image digest is recorded (which the IR always does)
