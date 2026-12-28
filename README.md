### 0. 環境構築

```
git clone https://github.com/developer-onizuka/my-toolkit-manager.git
cd my-toolkit-manager/
./install-csi-driver.sh 
kubectl apply -f storageclass-vm-nfs.yaml 
```
```
git clone https://github.com/intel/toolkit-manager.git
cd toolkit-manager/
chmod 775 toolkit_manager.sh 

cp -p ../my-toolkit-manager/requirements.yaml collections/requirements.yml
./toolkit_manager.sh configure
./toolkit_manager.sh init agent-toolkit

kubectl config view --raw --minify --flatten > ~/kubeconfig-existing.yaml
chmod 600 ~/kubeconfig-existing.yaml

cp -p ../my-toolkit-manager/global_config.yaml env/local/global_config.yaml 
./toolkit_manager.sh install agent_sandbox --only
```
```
kubectl get swp -A
kubectl get sandboxtemplate python-sandbox-template -n agent-sandbox-system \
  -o jsonpath='volumes={.spec.podTemplate.spec.volumes}{"\n"}mounts={.spec.podTemplate.spec.containers[0].volumeMounts}{"\n"}'

POD=$(kubectl get pods -n agent-sandbox-system -l app=python-pool -o jsonpath='{.items[0].metadata.name}')
echo "POD=$POD"
kubectl get pod "$POD" -n agent-sandbox-system \
  -o jsonpath='volumes={.spec.volumes}{"\n"}mounts={.spec.containers[0].volumeMounts}{"\n"}'

kubectl exec -n agent-sandbox-system "$POD" -- sh -c 'mount | grep -i nfs; df -hT /mnt/nfs 2>&1 || true'

kubectl get pvc -n agent-sandbox-system
```

### 1. イメージのビルドとプッシュ
```
git clone https://github.com/kubernetes-sigs/agent-sandbox
cd /home/vagrant/agent-sandbox/clients/integrations/mcp-server

sudo docker login -u developeronizuka
sudo docker build -t developeronizuka/sandbox-mcp-server:v1.0.12 .
sudo docker push developeronizuka/sandbox-mcp-server:v1.0.12
```

### 2. シークレットの登録
https://hub.docker.com/settings/security でDOCKERHUB_TOKENを確認もしくは再作成。
```
export ROUTER_TOKEN=$(kubectl create token default -n agent-sandbox-system --duration=1h)
export DOCKERHUB_USERNAME="developeronizuka"
read -s -p "Docker Hub PAT (Token): " DOCKERHUB_TOKEN && echo ""
export DOCKERHUB_TOKEN
```
### 3. PVCの作成
```
cat <<EOF > /home/vagrant/sandbox-nfs.yaml
apiVersion: v1
kind: PersistentVolumeClaim
metadata:
  name: sandbox-nfs-pvc
  namespace: agent-sandbox-system
spec:
  accessModes:
    - ReadWriteMany
  storageClassName: nfs-vm-csi
  resources:
    requests:
      storage: 10Gi
EOF

kubectl apply -f /home/vagrant/sandbox-nfs.yaml
kubectl get pvc sandbox-nfs-pvc -n agent-sandbox-system
```
```
cat <<'EOF' > /home/vagrant/python-sandbox-template.yaml
apiVersion: extensions.agents.x-k8s.io/v1beta1
kind: SandboxTemplate
metadata:
  name: python-sandbox-template
  namespace: agent-sandbox-system
  labels:
    app.kubernetes.io/managed-by: agentic-ai-stack
    toolkit-manager.intel.com/component: agent_sandbox
    toolkit-manager.intel.com/env: local
    toolkit-manager.intel.com/layer: agent-toolkit
spec:
  envVarsInjectionPolicy: Disallowed
  failedPodPolicy: Retain
  networkPolicyManagement: Managed
  service: true
  volumeClaimTemplatesPolicy: Disallowed
  podTemplate:
    metadata:
      labels:
        istio.io/dataplane-mode: none
    spec:
      volumes:
        - name: nfs-data
          persistentVolumeClaim:
            claimName: sandbox-nfs-pvc
      containers:
        - name: runtime
          image: registry.k8s.io/agent-sandbox/python-runtime-sandbox:v1.0.12
          imagePullPolicy: IfNotPresent
          ports:
            - containerPort: 8888
              name: api
              protocol: TCP
          volumeMounts:
            - name: nfs-data
              mountPath: /mnt/nfs
          resources:
            limits:
              cpu: 1000m
              memory: 1Gi
            requests:
              cpu: 250m
              memory: 256Mi
          securityContext:
            allowPrivilegeEscalation: false
            capabilities:
              drop:
                - ALL
            runAsNonRoot: true
            runAsUser: 1000
EOF

kubectl apply -f /home/vagrant/python-sandbox-template.yaml
kubectl get sandboxtemplate python-sandbox-template -n agent-sandbox-system \
  -o jsonpath='volumes={.spec.podTemplate.spec.volumes}{"\n"}mounts={.spec.podTemplate.spec.containers[0].volumeMounts}{"\n"}'
```
### 4. 統合 YAML の生成と適用
```
: "${ROUTER_TOKEN:?ROUTER_TOKEN is not set}"
: "${DOCKERHUB_USERNAME:?DOCKERHUB_USERNAME is not set}"
: "${DOCKERHUB_TOKEN:?DOCKERHUB_TOKEN is not set}"

DOCKER_CONFIG_JSON=$(printf '{"auths":{"https://index.docker.io/v1/":{"auth":"%s"}}}' \
  "$(printf '%s:%s' "$DOCKERHUB_USERNAME" "$DOCKERHUB_TOKEN" | base64 -w0)")
ROUTER_HEADERS_JSON=$(printf '{"Authorization":"Bearer %s"}' "$ROUTER_TOKEN")

cat <<EOF > /home/vagrant/sandbox-mcp-server.yaml
apiVersion: v1
kind: Secret
metadata:
  name: dockerhub-cred
  namespace: agent-sandbox-system
type: kubernetes.io/dockerconfigjson
stringData:
  .dockerconfigjson: '${DOCKER_CONFIG_JSON}'
---
apiVersion: v1
kind: Secret
metadata:
  name: sandbox-mcp-env
  namespace: agent-sandbox-system
type: Opaque
stringData:
  ROUTER_TOKEN: '${ROUTER_TOKEN}'
  K8S_SANDBOX_CONNECTION__EXTRA_HEADERS: '${ROUTER_HEADERS_JSON}'
---
apiVersion: v1
kind: ServiceAccount
metadata:
  name: sandbox-mcp-server
  namespace: agent-sandbox-system
---
apiVersion: rbac.authorization.k8s.io/v1
kind: ClusterRole
metadata:
  name: sandbox-mcp-server-role
rules:
  - apiGroups: ["extensions.agents.x-k8s.io"]
    resources: ["sandboxclaims"]
    verbs: ["get", "list", "watch", "create", "delete"]
  - apiGroups: ["agents.x-k8s.io"]
    resources: ["sandboxes"]
    verbs: ["get", "list", "watch"]
---
apiVersion: rbac.authorization.k8s.io/v1
kind: ClusterRoleBinding
metadata:
  name: sandbox-mcp-server-binding
subjects:
  - kind: ServiceAccount
    name: sandbox-mcp-server
    namespace: agent-sandbox-system
roleRef:
  apiGroup: rbac.authorization.k8s.io
  kind: ClusterRole
  name: sandbox-mcp-server-role
---
apiVersion: apps/v1
kind: Deployment
metadata:
  name: sandbox-mcp-server
  namespace: agent-sandbox-system
spec:
  replicas: 1
  selector:
    matchLabels:
      app: sandbox-mcp-server
  template:
    metadata:
      labels:
        app: sandbox-mcp-server
    spec:
      serviceAccountName: sandbox-mcp-server
      imagePullSecrets:
        - name: dockerhub-cred
      containers:
        - name: mcp-server
          image: developeronizuka/sandbox-mcp-server:v1.0.12
          imagePullPolicy: Always
          ports:
            - containerPort: 8000
              name: http
          envFrom:
            - secretRef:
                name: sandbox-mcp-token
            - secretRef:
                name: sandbox-mcp-env
          env:
            - name: K8S_SANDBOX_CONNECTION__TYPE
              value: "direct"
            - name: K8S_SANDBOX_CONNECTION__API_URL
              value: "http://sandbox-router-svc.agent-sandbox-system.svc.cluster.local:8080"
          readinessProbe:
            httpGet:
              path: /readyz
              port: 8000
            initialDelaySeconds: 5
            periodSeconds: 10
          livenessProbe:
            httpGet:
              path: /healthz
              port: 8000
            initialDelaySeconds: 10
            periodSeconds: 15
          resources:
            requests:
              cpu: "100m"
              memory: "256Mi"
            limits:
              cpu: "500m"
              memory: "512Mi"
---
apiVersion: v1
kind: Service
metadata:
  name: sandbox-mcp-server
  namespace: agent-sandbox-system
spec:
  type: LoadBalancer
  selector:
    app: sandbox-mcp-server
  ports:
    - name: http
      port: 8000
      targetPort: 8000
EOF

kubectl apply -f /home/vagrant/sandbox-mcp-server.yaml
#kubectl rollout status deployment/sandbox-mcp-server -n agent-sandbox-system --timeout=120s
```

### 5. Claude Desktopとの連携
~/Library/Application\ Support/Claude/claude_desktop_config.jsonを編集。
```
{
  "mcpServers": {
    "agent-sandbox": {
      "command": "npx",
      "args": [
        "-y",
        "mcp-remote",
        "http://127.0.0.1:18000/mcp",
        "--allow-http"
      ]
    }
  }
}
```
