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

from google.adk.tools.mcp_tool import McpToolset
from google.adk.tools.mcp_tool.mcp_session_manager import StdioConnectionParams

from mcp import StdioServerParameters


class LocalNetworkSkill:
    """Agent Skill that wraps local network diagnostics MCP tools."""

    def __init__(self):
        # Path to the custom MCP server script
        server_path = (
            "/home/hedie/.gemini/antigravity/scratch/devops-concierge/mcp/server.py"
        )

        # Configure local Stdio connection to the MCP server
        self.toolset = McpToolset(
            connection_params=StdioConnectionParams(
                server_params=StdioServerParameters(
                    command="uv",
                    args=["run", "python", server_path],
                ),
            ),
            tool_filter=["inspect_container_network", "test_port_binding"],
        )

    def get_tools(self) -> list:
        """Returns the list of tools provided by this skill."""
        return [self.toolset]
