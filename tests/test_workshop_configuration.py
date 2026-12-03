import contextlib
import io
import os
from pathlib import Path
import runpy
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]


class WorkshopConfigurationTests(unittest.TestCase):
    def test_blob_source_uses_storage_resource_id_without_account_key(self):
        storage_id = (
            "/subscriptions/test/resourceGroups/workshop/providers/"
            "Microsoft.Storage/storageAccounts/articles"
        )
        for suffix in ("", "/"):
            environment = {
                "AZURE_SEARCH_ENDPOINT": "https://workshop.search.windows.net",
                "AZURE_STORAGE_RESOURCE_ID": storage_id + suffix,
                "AZURE_STORAGE_CONTAINER_NAME": "shared-articles",
                "AZURE_OPENAI_ENDPOINT": "https://workshop.openai.azure.com",
                "AZURE_OPENAI_CHAT_DEPLOYMENT": "bootcamp-chat",
                "AZURE_OPENAI_CHAT_MODEL": "gpt-5.6-sol",
                "AZURE_OPENAI_EMBEDDING_DEPLOYMENT": "bootcamp-embedding",
                "AZURE_OPENAI_EMBEDDING_MODEL": "text-embedding-3-large",
                "KNOWLEDGE_SOURCE_NAME": "ks-helpdesk",
            }
            with (
                self.subTest(suffix=suffix),
                patch.dict(os.environ, environment, clear=True),
                patch("azure.identity.DefaultAzureCredential"),
                patch("azure.search.documents.indexes.SearchIndexClient") as client,
                contextlib.redirect_stdout(io.StringIO()),
            ):
                runpy.run_path(str(ROOT / "src" / "create-ks-blob-storage.py"))
            source = client.return_value.create_or_update_knowledge_source.call_args.args[0]
            parameters = source.azure_blob_parameters
            self.assertEqual(parameters.connection_string, f"ResourceId={storage_id}/;")
            self.assertEqual(parameters.container_name, "shared-articles")
            serialized = source.as_dict()
            self.assertEqual(
                serialized["azureBlobParameters"]["connectionString"],
                f"ResourceId={storage_id}/;",
            )

    def test_agent_uses_deployment_alias_instead_of_model_id(self):
        environment = {
            "FOUNDRY_PROJECT_CONNECTION_NAME": "helpdesk-connection",
            "FOUNDRY_AGENT_NAME": "helpdesk-agent",
            "KNOWLEDGE_BASE_NAME": "kb-helpdesk",
            "AZURE_OPENAI_CHAT_DEPLOYMENT": "bootcamp-chat",
            "AZURE_OPENAI_CHAT_MODEL": "gpt-5.6-sol",
            "FOUNDRY_PROJECT_ENDPOINT": "https://workshop.services.ai.azure.com/api/projects/lab2",
            "AZURE_SEARCH_ENDPOINT": "https://workshop.search.windows.net",
        }
        with (
            patch.dict(os.environ, environment, clear=True),
            patch("azure.identity.DefaultAzureCredential"),
            patch("azure.ai.projects.AIProjectClient") as client,
            contextlib.redirect_stdout(io.StringIO()),
        ):
            runpy.run_path(str(ROOT / "src" / "create-agent.py"))
        definition = client.return_value.agents.create_version.call_args.kwargs["definition"]
        self.assertEqual(definition.model, "bootcamp-chat")


if __name__ == "__main__":
    unittest.main()
