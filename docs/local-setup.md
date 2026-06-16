# Local Development Setup

This guide gets you from zero to a running Argo Workflows instance on a local Kubernetes cluster with a container registry that kind pods can pull from.

**Time estimate:** 20–30 minutes on a first run.

---

## Prerequisites

Install these before starting:

```bash
brew install kind kubectl helm

# Argo CLI
brew install argo
```

Verify:
```bash
kind version       # >= 0.23
kubectl version --client  # >= 1.29
helm version       # >= 3.14
argo version       # >= 3.5
```

---

## 1. Create the kind cluster

The cluster config maps a local registry and exposes the Argo UI port.

```bash
cat <<EOF | kind create cluster --name pipeforge --config=-
kind: Cluster
apiVersion: kind.x-k8s.io/v1alpha4
nodes:
  - role: control-plane
    extraPortMappings:
      - containerPort: 2746   # Argo Workflows UI
        hostPort: 2746
        protocol: TCP
      - containerPort: 30080  # PipeForge control plane (Phase 3)
        hostPort: 30080
        protocol: TCP
containerdConfigPatches:
  - |-
    [plugins."io.containerd.grpc.v1.cri".registry.mirrors."localhost:5001"]
      endpoint = ["http://registry:5000"]
EOF
```

---

## 2. Start a local container registry

```bash
# Create a registry container (if not already running)
docker run -d --restart=always -p 5001:5000 --name pipeforge-registry registry:2

# Connect the registry to the kind network so cluster nodes can reach it
docker network connect kind pipeforge-registry || true

# Verify push/pull works
docker pull alpine:3.19
docker tag alpine:3.19 localhost:5001/alpine:3.19
docker push localhost:5001/alpine:3.19
```

---

## 3. Install Argo Workflows

```bash
kubectl create namespace argo

kubectl apply -n argo \
  -f https://github.com/argoproj/argo-workflows/releases/download/v3.5.8/install.yaml

# Wait for the controller to be ready
kubectl wait --for=condition=available deployment/workflow-controller -n argo --timeout=120s
kubectl wait --for=condition=available deployment/argo-server -n argo --timeout=120s
```

### Configure artifact storage (MinIO, local)

Argo needs object storage to pass artifacts between steps. For local dev we use MinIO:

```bash
helm repo add minio https://charts.min.io/
helm repo update

helm install minio minio/minio \
  --namespace argo \
  --set rootUser=pipeforge \
  --set rootPassword=pipeforge123 \
  --set mode=standalone \
  --set persistence.enabled=false \
  --set service.type=NodePort

# Create the artifacts bucket
kubectl run minio-setup --image=minio/mc --restart=Never -n argo -- \
  /bin/sh -c "mc alias set local http://minio:9000 pipeforge pipeforge123 && mc mb local/pipeforge-artifacts"
```

Patch the Argo controller config to use MinIO:

```bash
kubectl patch configmap workflow-controller-configmap -n argo --type merge -p '
{
  "data": {
    "artifactRepository": "{\"s3\":{\"bucket\":\"pipeforge-artifacts\",\"endpoint\":\"minio.argo:9000\",\"insecure\":true,\"accessKeySecret\":{\"name\":\"my-minio-cred\",\"key\":\"accesskey\"},\"secretKeySecret\":{\"name\":\"my-minio-cred\",\"key\":\"secretkey\"}}}"
  }
}'

kubectl create secret generic my-minio-cred -n argo \
  --from-literal=accesskey=pipeforge \
  --from-literal=secretkey=pipeforge123 \
  --dry-run=client -o yaml | kubectl apply -f -
```

---

## 4. Configure RBAC

Argo needs permission to create pods:

```bash
kubectl create rolebinding argo-workflow-rb \
  --clusterrole=admin \
  --serviceaccount=argo:default \
  --namespace=argo
```

---

## 5. Access the Argo UI

```bash
# In a separate terminal — keep this running
kubectl port-forward -n argo deployment/argo-server 2746:2746

# Open http://localhost:2746
```

The UI shows all workflow runs, steps, logs, and artifacts.

---

## 6. Verify with the hello-world workflow

```bash
argo submit -n argo --watch infra/argo/hello-world.yaml
```

You should see the workflow move through `Pending → Running → Succeeded` in the terminal and in the UI.

---

## Teardown

```bash
kind delete cluster --name pipeforge
docker stop pipeforge-registry && docker rm pipeforge-registry
```

---

## Troubleshooting

**Pods stuck in `ImagePullBackOff`**
The kind cluster can't reach the local registry. Re-run the `docker network connect kind pipeforge-registry` step and confirm the containerd mirror config was applied (it's in the kind cluster config above).

**Workflow stuck in `Pending`**
Check the controller logs: `kubectl logs -n argo deployment/workflow-controller`. Usually RBAC or artifact config.

**Artifact step fails with S3 error**
Verify MinIO is running (`kubectl get pods -n argo`) and the secret values match what you set during install.
