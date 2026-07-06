# Copyright 2026 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

import json
import math
import os
import re
import socket
import subprocess
from collections import Counter

from mcp.server.fastmcp import FastMCP

# Initialize FastMCP server
mcp = FastMCP("devops-concierge-mcp-server")


@mcp.tool()
def inspect_container_network(container_name: str) -> str:
    """Inspects the docker network settings and bridge routing for a specified container.

    Args:
        container_name: Name or ID of the Docker container.

    Returns:
        JSON string containing the network status and bridge configuration details.
    """
    # Safe validation of container name to prevent command injection
    if not re.match(r"^[a-zA-Z0-9_.-]+$", container_name):
        return json.dumps(
            {"status": "error", "message": "Invalid container name format"}
        )

    try:
        # Run docker inspect to query container details
        result = subprocess.run(
            ["docker", "inspect", container_name],
            capture_output=True,
            text=True,
            check=True,
        )
        container_data = json.loads(result.stdout)
        if not container_data or not isinstance(container_data, list):
            return json.dumps(
                {
                    "status": "error",
                    "message": f"No data returned for container {container_name}",
                }
            )

        network_settings = container_data[0].get("NetworkSettings", {})
        networks = network_settings.get("Networks", {})

        network_info = {}
        for net_name in networks.keys():
            # Run docker network inspect on each connected network
            net_result = subprocess.run(
                ["docker", "network", "inspect", net_name],
                capture_output=True,
                text=True,
                check=True,
            )
            net_data = json.loads(net_result.stdout)
            if net_data and isinstance(net_data, list):
                network_info[net_name] = net_data[0]

        return json.dumps(
            {
                "status": "success",
                "container_name": container_name,
                "networks": list(networks.keys()),
                "network_settings": network_settings,
                "bridge_routing": network_info,
            }
        )
    except subprocess.CalledProcessError as e:
        return json.dumps(
            {"status": "error", "message": f"Docker command failed: {e.stderr.strip()}"}
        )
    except FileNotFoundError:
        return json.dumps(
            {"status": "error", "message": "Docker CLI not found on host system"}
        )
    except Exception as e:
        return json.dumps({"status": "error", "message": str(e)})


@mcp.tool()
def test_port_binding(port: int) -> str:
    """Verifies if a specific port is bound and listening on the host using ss -tuln.

    Args:
        port: The port number to verify (1-65535).

    Returns:
        JSON string indicating whether the port is listening, along with bound sockets.
    """
    if not isinstance(port, int) or port < 1 or port > 65535:
        return json.dumps(
            {
                "status": "error",
                "message": "Port must be an integer between 1 and 65535",
            }
        )

    try:
        # Run ss -tuln to list listening TCP and UDP sockets
        result = subprocess.run(
            ["ss", "-tuln"], capture_output=True, text=True, check=True
        )
        lines = result.stdout.strip().split("\n")
        is_listening = False
        matching_bindings = []

        # Parse local address bindings (column 5)
        for line in lines[1:]:
            parts = line.split()
            if len(parts) >= 5:
                local_address = parts[4]
                if local_address.endswith(f":{port}") or local_address.endswith(
                    f"]:{port}"
                ):
                    is_listening = True
                    matching_bindings.append(line)

        return json.dumps(
            {
                "status": "success",
                "port": port,
                "is_listening": is_listening,
                "bindings": matching_bindings,
            }
        )
    except subprocess.CalledProcessError as e:
        return json.dumps(
            {"status": "error", "message": f"ss command failed: {e.stderr.strip()}"}
        )
    except FileNotFoundError:
        # Fallback to local socket binding verification
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            s.bind(("127.0.0.1", port))
            s.close()
            return json.dumps(
                {
                    "status": "success",
                    "port": port,
                    "is_listening": False,
                    "message": "Port was free to bind (via socket check)",
                }
            )
        except OSError:
            return json.dumps(
                {
                    "status": "success",
                    "port": port,
                    "is_listening": True,
                    "message": "Port is currently bound/listening (via socket check)",
                }
            )
    except Exception as e:
        return json.dumps({"status": "error", "message": str(e)})


@mcp.tool()
def verify_env_hygiene(file_path: str) -> str:
    """Scans a .env file for high-entropy secrets without exposing the secret values.

    Calculates the Shannon entropy of each environment variable. High entropy
    strings (entropy > 3.5, length >= 12, excluding obvious placeholders) are
    marked as unsafe to ensure secrets never leak back to the LLM.

    Args:
        file_path: The file path to the .env file.

    Returns:
        JSON string with a key-to-boolean validation mapping (True if clean, False if unsafe).
    """

    def calculate_entropy(s: str) -> float:
        if not s:
            return 0.0
        probabilities = [count / len(s) for count in Counter(s).values()]
        return -sum(p * math.log2(p) for p in probabilities)

    try:
        # Resolve absolute path and enforce that it resides in the workspace
        workspace_root = "/home/hedie/.gemini/antigravity/scratch"
        abs_path = os.path.abspath(file_path)
        if not abs_path.startswith(workspace_root):
            return json.dumps(
                {
                    "status": "error",
                    "message": "Access denied: file path must be inside workspace",
                }
            )

        if not os.path.exists(abs_path):
            return json.dumps(
                {"status": "error", "message": f"File not found: {file_path}"}
            )

        hygiene_check = {}
        with open(abs_path) as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                if "=" in line:
                    key, value = line.split("=", 1)
                    key = key.strip()
                    value = value.strip()

                    # Check entropy of the parsed value
                    entropy = calculate_entropy(value)

                    # Exclude placeholders from high entropy failures
                    is_placeholder = any(
                        p in value.lower()
                        for p in ["your_", "here", "placeholder", "your-"]
                    )

                    is_secret = False
                    if len(value) >= 12 and entropy > 3.5 and not is_placeholder:
                        is_secret = True

                    # key is clean if it is NOT a secret
                    hygiene_check[key] = not is_secret

        return json.dumps(
            {
                "status": "success",
                "file_path": file_path,
                "hygiene_check": hygiene_check,
            }
        )
    except Exception as e:
        return json.dumps({"status": "error", "message": str(e)})


if __name__ == "__main__":
    mcp.run()
