# DevOps Concierge - Project Handoff and Status Report

This document serves as a comprehensive technical handoff for the senior engineer taking over the development of the **DevOps Concierge** agent.

---

## 1. Architecture Overview

The DevOps Concierge project is built using the Google ADK 2.0 framework and structured as a Stateful Multi-Agent Orchestration Graph.

### A. Stateful Graph Core (`core/graph.py`)
- **`SessionState`**: A Pydantic schema model capturing and validating session state changes:
  - `messages`: Chronological list of conversational logs.
  - `active_task`: A string holding the currently active troubleshooting category (`network_troubleshooting`, `security_troubleshooting`, etc.).
  - `diagnostic_logs`: Dictionary capturing JSON-RPC outputs from MCP tools.
  - `pending_patch`: String representing proposed system fixes (diffs) awaiting validation.

- **Graph Structure (Nodes & Edges)**:
  - **`START`** → **`Coordinator`**
  - **`Coordinator`** (Functions as a routing agent that triages user input, sets `active_task`, and routes):
    - Routes `"network"` to **`Network_Specialist`**
    - Routes `"security"` to **`Security_Specialist`**
    - Routes `"__DEFAULT__"` to **`Default_Triage`**
  - **`Network_Specialist`** & **`Security_Specialist`** (Specialist LLM agent nodes with specific toolsets) → **`Security_Gate`**
  - **`Security_Gate`** (HITL breakpoint node executing before completion).

### B. Custom Model Context Protocol (MCP) Server (`mcp/server.py`)
Exposes a local stdio-based JSON-RPC interface with three read-only tools:
1. `inspect_container_network(container_name)`: Checks docker network configurations and bridge routing.
2. `test_port_binding(port)`: Runs `ss -tuln` to check listening ports, falling back to localized socket binding tests if `ss` is missing.
3. `verify_env_hygiene(file_path)`: Scans a `.env` file using Shannon entropy analysis to flag high-entropy strings (passwords/keys) while preventing secret values from leaking back into the LLM context.

### C. Agent Skills (`skills/`)
Exposes two custom ADK 2.0 skills wrapping the custom MCP server tools:
- **`LocalNetworkSkill`**: Wraps the network inspect and port binding tools, bound exclusively to `Network_Specialist`.
- **`EnvAuditSkill`**: Wraps the environment file scanner tool, bound exclusively to `Security_Specialist`.

---

## 2. Execution History & Hurdles

### A. Package Restructuring (`app/` to `agents/`)
- **Hurdle**: The template scaffold directory was renamed to `agents/` to align with the core orchestration structure.
- **Resolution**: Updated `agents-cli-manifest.yaml` to direct CLI commands to `agents/` and modified python imports across `fast_api_app.py`, `agent.py`, and test packages.

### B. ADK 2.0 Duplicate Graph Edges Validation
- **Hurdle**: ADK 2.0 validates edges and throws a ValidationError if there are duplicate source-to-target paths (e.g. routing both `"network"` and `"__DEFAULT__"` to the `Network_Specialist`).
- **Resolution**: Introduced a dedicated `Default_Triage` node as the target for the `"__DEFAULT__"` route, separating the fallback path and keeping target nodes distinct.

### C. Python Import Namespace Clash with Local `/mcp` Directory
- **Hurdle**: Having a local folder named `mcp/` containing `__init__.py` caused python to import the empty local package instead of the third-party `mcp` SDK package, raising `ModuleNotFoundError`.
- **Resolution**: Removed `mcp/__init__.py` to keep the folder as a regular project subdirectory. Updated `pyproject.toml` wheel build targets to exclude `mcp`. For testing/verification scripts, loaded the local MCP server module using python's `importlib` path loader.

---

## 3. Security Audit

- **HITL Breakpoint (`Security_Gate` Node)**:
  - Defined as a `FunctionNode` with `rerun_on_resume=True`.
  - If `pending_patch` is populated, the node prints the proposed diff to the console, yields a `RequestInput` breakpoint with the `patch_approval` interrupt ID, and pauses the runner.
  - Once resumed, it checks the user input inside `ctx.resume_inputs` to either proceed or halt.

- **Pre-commit Scanning**:
  - Installed `pre-commit` and `semgrep` to the project's pyproject dependencies.
  - Configured [.pre-commit-config.yaml](file:///home/hedie/.gemini/antigravity/scratch/devops-concierge/.pre-commit-config.yaml) running a local semgrep rule defined in [semgrep-rules.yaml](file:///home/hedie/.gemini/antigravity/scratch/devops-concierge/semgrep-rules.yaml).
  - The Semgrep scanner analyzes python code for assignments containing keys like `api_key` matching `AIzaSy...` (tested successfully using a mock secret key in [tests/mock_secrets.py](file:///home/hedie/.gemini/antigravity/scratch/devops-concierge/tests/mock_secrets.py)).

---

## 4. Readiness & Pending Tasks

| Component | Status | Readiness Notes / Production Gaps |
|---|---|---|
| **Graph Core & Skills** | 100% Complete | Graph routing, state schemas, and custom skills bindings are fully verified. |
| **Local MCP Server** | 100% Complete | Registered workspace-wide (`mcp_config.json`, `.vscode/settings.json`) and globally. |
| **Secret Scanning** | 100% Complete | Pre-commit hooks installed and blocking secrets. |
| **Containerization** | Ready (Local) | [Dockerfile](file:///home/hedie/.gemini/antigravity/scratch/devops-concierge/Dockerfile) is configured to build the FastAPI app image. |
| **Cloud Deployment** | Pending | Requires a GCP Cloud Run target setup or GKE config. |
| **Credential Manager** | Pending | Needs Vertex AI / GCP ADC service account setup for production LLM calls. |
| **CI/CD Pipeline** | Pending | Needs a GitHub Actions or Cloud Build pipeline config for production deployments. |
