import os

from k8s_agent_sandbox import SandboxClient
from k8s_agent_sandbox.models import SandboxDirectConnectionConfig

router_token = os.environ["ROUTER_TOKEN"]

client = SandboxClient(
    connection_config=SandboxDirectConnectionConfig(
        api_url="http://localhost:8080",
        extra_headers={"Authorization": f"Bearer {router_token}"},
    )
)

print("client initialized:", client)

sandbox = client.create_sandbox(
    warmpool="python-pool",
    namespace="agent-sandbox-system",
)

try:
    result = sandbox.commands.run("python3 -c \"print('Hello from in-cluster sandbox!')\"")
    print(result.stdout)
finally:
    sandbox.terminate()
