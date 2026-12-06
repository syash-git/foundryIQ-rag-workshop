# Foundry IQ Workshop: IT Help Desk RAG

Build a retrieval-augmented generation (RAG) application for an IT help desk using Microsoft Foundry (formerly Azure AI Foundry) and Foundry IQ. Learn how knowledge sources connect enterprise content to a retrieval pipeline, how a knowledge base orchestrates retrieval, and how a Foundry agent uses that knowledge to answer questions about IT help desk articles. The workshop uses Azure Blob Storage for documents, Azure AI Search for ingestion and retrieval, and Azure OpenAI models for embeddings and answer generation. Modules 1-3 cover the knowledge source, knowledge base, and agent, including portal configuration needed to enable grounded answers. Module 4 runs a minimal local Streamlit chat application.

## Prerequisites

- [uv](https://docs.astral.sh/uv/getting-started/installation/), Azure CLI, and an
  editor such as VS Code. uv manages Python 3.11.9 using `.python-version`.
- An Azure subscription and permission to use the workshop resources. Ask your administrator to provision resources and assign roles before the session if necessary.
- An Azure AI Search service in a region and tier supporting the agentic retrieval features used by the installed SDK, with semantic ranker enabled where required.
- A storage account and a blob container containing approved, non-sensitive IT help desk articles. Upload a few supported text documents or PDFs about topics such as password reset, VPN access, and software installation. Sample articles are not included in this repository.
- A Microsoft Foundry project, not a hub-based project, and deployed chat and embedding models. Verify model availability, quota, and agentic retrieval compatibility in your selected region.
- Network access from your workstation to Search and Foundry, and from Search to storage and the model endpoints. Private networking requires additional administrator configuration.
- A browser for the [Azure portal](https://portal.azure.com/) and [Microsoft Foundry portal](https://ai.azure.com/).

### Authentication And Permissions

The scripts use `DefaultAzureCredential`. Azure CLI sign-in supplies a local development identity unless an earlier credential in that chain takes precedence. Sign-in alone does not grant service permissions.

| Identity | Required access |
| --- | --- |
| Workshop participant | Search Service Contributor and Search Index Data Contributor on Search for knowledge-source setup; Search Index Data Reader for retrieval checks. |
| Workshop participant | Foundry User (formerly Azure AI User) for agent creation and model access; Foundry Project Manager or equivalent connection-management permission for Module 3. Portal role names can vary during rollout. |
| Search service managed identity | Permission to invoke the embedding and chat deployments. For Azure OpenAI, assign Cognitive Services OpenAI User on the model resource. Follow the linked service guidance for any additional Foundry resource permissions. |
| Search service system-assigned managed identity | Storage Blob Data Reader on the storage account or target container for blob ingestion. |
| Foundry project managed identity | Search Index Data Reader on Search for the agent's knowledge-base connection in Module 3. |

The blob script uses a keyless storage resource-ID connection. Enable the Search
service's system-assigned managed identity and grant it Storage Blob Data Reader
on the storage account or target container. Storage networking must allow access
from Search. Your local `DefaultAzureCredential` authenticates calls to Search;
the Search identity reads blobs. Storage account keys, list-keys permission, and
shared-key access are not required. Role assignment requires an administrator
with suitable IAM permissions; allow time for changes to propagate.

### Verify Workshop Prerequisites With Copilot

Use `/foundry-workshop-preflight <resource-group-name>` in GitHub Copilot, or ask
it to verify workshop readiness for a resource group. The repository
[preflight skill](.github/skills/foundry-workshop-preflight/SKILL.md) discovers
resources and checks participant/service-identity permissions using read-only
Azure queries. Sign in with Azure CLI first; no `.env` or application environment
variables are needed. It uses the current subscription unless you supply one.
If multiple resource combinations are possible, it asks which to verify.
It checks the storage account and container, not blob contents, and excludes
provisioning-administrator permissions. It reports checks it cannot prove as
UNKNOWN rather than assuming access.

## Setup

### Local Setup

Clone the repository first, then run the remaining steps from the repository root. No Azure resources are provisioned by these setup commands.

### 1. Clone The Repository

```powershell
git clone https://github.com/syash-git/foundryIQ-rag-workshop.git
cd foundryIQ-rag-workshop
```

### 2. Sync Python And Dependencies

```powershell
uv --version
uv sync --locked
```

Install uv using the linked instructions if it is not available. The same
commands work in Bash on macOS and Linux. uv downloads the pinned Python when
needed, creates `.venv`, and installs the dependencies. Follow your
organization's software-installation policy.

Activate the environment in your terminal so that `python` uses the installed
packages. From the repository root, use the command for your shell:

**Bash or Zsh (Linux/macOS):**

```bash
source .venv/bin/activate
```

**PowerShell (Windows):**

```powershell
.\.venv\Scripts\Activate.ps1
```

For PowerShell on Linux/macOS, use `. .venv/bin/Activate.ps1` instead. Verify
the active Python with `python --version`. Activation lasts only for the current
terminal; repeat it when opening a new one. Run `deactivate` when finished.
The module commands also work without activation because `uv run --locked`
selects the project environment automatically. Do not install packages
separately with pip.

Dependencies are declared in [pyproject.toml](pyproject.toml).
[uv.lock](uv.lock) records the resolved versions.

Commit both files when updating dependencies with `uv add` or `uv lock`.
`--locked` prevents workshop runs from silently changing the lockfile. The
repository includes a preview Search SDK dependency; examples in newer service
documentation may use different API contracts.

### 3. Sign In To Azure

```powershell
az login
```

### 4. Create And Load Environment Variables

Check the container name, model deployments, and component names in
[env.example](env.example). Then run from the repository root:

```powershell
.\scripts\setup_env.ps1 --resource-group "<resource-group-name>"
```

```bash
source scripts/setup_env.sh --resource-group "<resource-group-name>"
```

Shell scripts must use LF line endings, not Windows CRLF. The repository's
`.gitattributes` enforces LF on Git checkout; preserve LF when editing them.

The scripts discover your Azure resources, create `.env` from the template, and
load all variables into this terminal. Select a Foundry project if prompted.
No Azure resources are changed or storage keys retrieved. The wrappers use
`uv run --locked` for Python while loading variables into the current shell.

**Each run overwrites `.env`: custom values reset to template defaults.**
To change container, deployment, or component names, edit the template and
rerun the same command. Keep `.env` private.

Continue after you see:

```text
Workshop environment loaded into the current terminal.
```

### 5. Start The Modules

In the same terminal, enter [src](src) once:

```powershell
cd src
```

Run the modules in order from this directory. The environment stays loaded.
If you open a new terminal, activate `.venv` and repeat Step 4 from the
repository root before entering `src`. uv finds the parent project automatically
from `src`.

## Workshop Modules

| Module | Outcome | Starting script |
| --- | --- | --- |
| [Module 1: Create A Blob Knowledge Source](modules/module-01-knowledge-source.md) | Connect IT help desk documents to managed ingestion. | [create-ks-blob-storage.py](src/create-ks-blob-storage.py) |
| [Module 2: Create A Knowledge Base](modules/module-02-knowledge-base.md) | Configure retrieval and inspect the underlying Search objects. | [create-kb.py](src/create-kb.py) |
| [Module 3: Create A RAG Agent](modules/module-03-rag-agent.md) | Create an agent, attach the knowledge base, and verify it in Foundry. | [create-agent.py](src/create-agent.py) |
| [Module 4: Invoke The Agent With A Local Web App](modules/module-04-local-web-app.md) | Chat with the existing agent locally. | [rag_webapp.py](src/rag_webapp.py) |

The modules describe the shared component names and retrieval configuration.
Verify ingestion and knowledge-base connections before relying on agent answers.
