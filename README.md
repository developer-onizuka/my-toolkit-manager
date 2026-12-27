```
git clone https://github.com/developer-onizuka/strands-agents-mcp
cd strands-agents-mcp/
./install-csi-driver.sh 
kubectl apply -f storageclass-vm-nfs.yaml 

git clone https://github.com/intel/toolkit-manager.git
cd toolkit-manager/
chmod 775 toolkit_manager.sh 
sed -i 's/version: "6.3.0"/version: "6.2.0"/' ./collections/requirements.yml
./toolkit_manager.sh configure
./toolkit_manager.sh init agent-toolkit

kubectl config view --raw --minify --flatten > ~/kubeconfig-existing.yaml
chmod 600 ~/kubeconfig-existing.yaml

vi env/local/global_config.yaml 
./toolkit_manager.sh install agent-toolkit --skip nri_cpu_balloons
```
