# PipeForge

An Internal Developer Platform for data pipelines. Define a pipeline through a visual UI or form, author transformation logic in an in-browser IDE, and the platform handles the rest: storing the pipeline as an Intermediate Representation (IR), building each transform into a versioned container, and compiling the IR into an Argo Workflow whose steps are pod invocations of those containers — running natively on Kubernetes.

---

## Design Philosophy

**IR is the source of truth.** The UI never generates Argo manifests directly. It produces IR; a compiler turns IR into Argo Workflow CRDs. This keeps the multi-runtime door open (Airflow is the second backend) and makes lineage nearly free, since the IR already encodes the pipeline graph.

**Logic lives in containers; workflows stay thin.** User code is never inlined into the generated workflow. The flow is strictly:

```
UI/IDE → IR → Compiler → Argo Workflow CRD → kubectl apply
```

No round-tripping. No bidirectional sync. One authoring direction.

**Versioning by content hash.** A transform's image tag is derived from a hash of its code + declared dependencies. Identical code → identical tag → reproducible runs and trivial replay.

---

## Architecture

```
UI (graph + form)  ┐
                   ├──> IR (validated JSON) ──> Compiler ──> Argo Workflow CRD ──> kubectl apply
IDE / file ref ────┘                │             │                                    │
        │                           │             └─(2nd backend)─> Airflow DAG        ▼
        ▼                           │                                          Kubernetes (kind locally)
  Build Service ──> image (content-hashed) ──> Registry ──────────────────────────────┘
                                    │
                                    ▼
                          Lineage view (reads IR)
```

### Components

| Component | Responsibility |
|---|---|
| **Transform contract + helper lib** | Defines the `transform(inputs) -> dict` API; provides thin I/O helpers |
| **IR schema + validator** | JSON Schema; accepts valid IRs, rejects malformed ones loudly |
| **Build service** | Code + requirements → content-hashed image → registry → digest |
| **Compiler (Argo)** | IR → Argo Workflow CRD; each transform node becomes a DAG template step |
| **Compiler (Airflow)** | Same IR → Airflow DAG; proves multi-runtime thesis |
| **Control plane API** | FastAPI; stores pipelines/IRs in PostgreSQL; orchestrates build + compile + apply |
| **UI** | React Flow graph editor + form mode + Monaco IDE |
| **Lineage view** | Read-only graph rendered directly from the IR |
| **Observability** | Prometheus + Grafana on Argo controller + pod metrics |

---

## The Transform Contract

A transform is a Python module exposing a single function:

```python
def transform(inputs: dict) -> dict:
    ...
```

- `inputs` maps each upstream edge name to an **artifact reference** (e.g. a path to a Parquet/CSV file in object storage) — not raw in-memory data. Transforms are decoupled from data volume.
- The return value maps each output edge name to a written artifact reference.
- Dependencies are declared in a `requirements.txt` alongside the function. The build service installs exactly these into the image.
- A thin helper library provides `read_parquet(ref)`, `write_parquet(df, ref)`, logging, and metric emission — a convention, not a heavyweight framework.

---

## IR Schema

The IR is the engine-agnostic source of truth. It is validated by JSON Schema before it can be compiled — a bad IR fails loudly here, not at `kubectl apply`.

```json
{
  "pipeline": "fraud_detection",
  "schedule": "0 * * * *",
  "nodes": [
    { "id": "src",   "type": "source",    "kind": "file",       "config": { "path": "s3://raw/tx/" } },
    { "id": "clean", "type": "transform", "image": "cleaner@sha256:...", "inputs": ["src"] },
    { "id": "score", "type": "transform", "image": "fraud@sha256:...",  "inputs": ["clean"] },
    { "id": "sink",  "type": "sink",      "kind": "clickhouse", "inputs": ["score"], "config": { "table": "scored_tx" } }
  ]
}
```

Key properties:
- Nodes carry an engine-neutral `type`; edges are expressed via `inputs` (this *is* the lineage graph)
- Transform nodes reference an immutable image digest, never inline code
- No Argo-specific or Airflow-specific fields — engine specifics live only in the compilers

---

## Tech Stack

| Layer | Choice | Notes |
|---|---|---|
| Control plane | Python (FastAPI) | Faster to ship; revisit Go only if time allows |
| Metadata store | PostgreSQL | Pipelines, IR versions, build records, run history |
| Execution (primary) | Argo Workflows | Workflows generated as CRDs, applied to the cluster |
| Execution (2nd backend) | Airflow | Proves multi-runtime; DAGs generated from the same IR |
| Runtime | Kubernetes (kind locally) | Transforms run as pods |
| Containers | Docker | Built by the build service |
| Registry | Local registry / GHCR | Stores content-hashed transform images |
| UI | React + React Flow + Monaco | Monaco gives in-browser IDE cheaply |
| Monitoring | Prometheus + Grafana | Argo exposes controller metrics out of the box |

---

## Milestones

### Phase 0 — Design (Week 1)
Write the transform contract. Draft and validate the IR schema with hand-written example IRs. Stand up a local kind cluster with the Argo Workflows controller installed.

*Exit: reviewed contract doc, JSON Schema that accepts good IRs and rejects malformed ones, `argo submit` working on a hand-written hello-world workflow.*

### Phase 1 — Compile + Run, Hardcoded (Weeks 2–3)
Hand-write one IR JSON. Build a compiler that turns it into an Argo Workflow CRD. Manually build two transform images. Get one linear pipeline running end-to-end on kind.

*Exit: a real pipeline runs from a checked-in IR, no UI involved. **This is the single most important milestone — it proves the architecture.***

### Phase 2 — Build Service + Reproducibility (Weeks 4–5)
Automate: code + requirements → image → content hash → push → digest into IR. Re-running identical code produces the identical tag.

*Exit: changing a transform's code produces a new image/run; reverting reproduces the old one.*

### Phase 3 — Control Plane + Persistence (Weeks 6–7)
FastAPI service; store pipelines and IR versions in PostgreSQL; endpoints to create/update a pipeline, trigger build+compile+apply, and list run history.

*Exit: a pipeline can be created and deployed entirely via API calls.*

### Phase 4 — UI (Weeks 8–9)
React Flow graph editor + form mode + Monaco IDE for authoring transforms. UI talks only to the control plane and only ever produces IR.

*Exit: a user creates a pipeline, writes a transform in the browser, and deploys it without touching a terminal.*

### Phase 5 — Multi-Runtime Proof + Lineage + Polish (Weeks 10–12)
Add the Airflow compiler as a second backend emitting a DAG from the *same* IR. Read-only lineage graph rendered from the IR. Prometheus/Grafana dashboards. Documentation, recorded demo, and architecture decision record.

*Exit: a stranger can read the repo, understand the design, watch the demo, and see one IR compile to two engines.*

---

## Explicit Scope Cuts

These are deliberate decisions, not omissions. Each has an extension point built in:

| Cut | Extension point |
|---|---|
| **Airflow backend** | Built only for the linear-pipeline case — enough to prove multi-runtime. Not feature-complete. |
| **Further engines (Dagster, Kestra)** | IR is engine-neutral; a new engine is a new `Compiler` implementation. |
| **Terraform/Helm generation** | Stubbed; the compile step has a clear seam where infra generation plugs in. |
| **Bidirectional sync / Python SDK authoring** | Explicitly out. One authoring direction only. |
| **Replay, A/B pipelines, cost estimation, AI generation** | Designed-for, not built. Content-hashing already lays the replay groundwork. |

---

## Why Argo over Airflow (Primary Engine)

Both were seriously considered. Airflow wins on ecosystem recognition and has a more mature UI. Argo wins on architectural fit:

- The whole stack is Kubernetes-native
- An Argo Workflow step *is* a container spec — near-zero impedance between "the IR says run image X" and the emitted manifest
- Airflow in this context would act as little more than a scheduler firing `KubernetesPodOperator` tasks, carrying its full operational weight (scheduler, webserver, workers, metadata DB) for features the platform barely uses

The recognition gap is addressed by keeping Airflow as a documented second backend — the multi-runtime story is the talking point, not the gap.

---

## What Makes This Different

- A real **IR + compiler** separation — the thing that distinguishes a platform from a code generator
- **IR compiles to native Kubernetes resources (Argo CRDs)** — the clearest expression of "infrastructure from a spec"
- **One IR, two engines (Argo + Airflow)** — concrete proof of multi-runtime design
- **Reproducibility via content-hashed images** — supply chain, rollback, and replay built in from day one
- **A deliberately designed transform contract** — shows API and abstraction judgment
- **Honest, documented scope cuts with extension points** — engineering maturity over feature count
