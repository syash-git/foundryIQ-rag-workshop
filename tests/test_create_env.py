import argparse
import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "create_env.py"
SPEC = importlib.util.spec_from_file_location("create_env", SCRIPT)
create_env = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(create_env)


class CreateEnvTests(unittest.TestCase):
    def setUp(self):
        self.args = argparse.Namespace(
            resource_group="workshop", foundry_account=None,
            project_name=None, openai_account=None,
            storage_account=None, search_service=None,
        )
        self.project = {
            "name": "helpdesk",
            "id": "/subscriptions/test/resourceGroups/workshop/providers/"
                  "Microsoft.CognitiveServices/accounts/foundry/projects/helpdesk",
            "properties": {"endpoints": {
                "AI Foundry API": "https://foundry.services.ai.azure.com/api/projects/helpdesk",
            }},
        }
        self.account = {
            "name": "foundry", "kind": "AIServices",
            "properties": {"endpoints": {
                "OpenAI Language Model Instance API": "https://foundry.openai.azure.com/",
            }},
        }
        self.responses = [
            [self.account], [self.project], self.account,
            [{
                "name": "storage", "allowSharedKeyAccess": False,
                "id": "/subscriptions/test/resourceGroups/workshop/providers/"
                      "Microsoft.Storage/storageAccounts/storage",
            }],
            [{"name": "workshop-search"}],
        ]

    def test_creates_discovered_values_preserving_template_defaults_and_newlines(self):
        template = (
            "# Workshop\r\n"
            "FOUNDRY_PROJECT_ENDPOINT=placeholder\r\n"
            "FOUNDRY_PROJECT_RESOURCE_ID=placeholder\r\n"
            "AZURE_OPENAI_ENDPOINT=\r\n"
            "AZURE_STORAGE_RESOURCE_ID=\r\n"
            "AZURE_SEARCH_ENDPOINT=\r\n"
            "AZURE_STORAGE_CONTAINER_NAME=shared-articles\r\n"
            "KNOWLEDGE_BASE_NAME=kb-it-desk\r\n"
        )
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "env.example").write_bytes(template.encode())
            captured = io.StringIO()
            with (
                patch.object(create_env, "ROOT", root),
                patch.object(create_env, "azure_cli_command", return_value=["az"]),
                patch.object(create_env, "az_json", side_effect=self.responses),
                contextlib.redirect_stdout(captured),
            ):
                self.assertEqual(create_env.main(["--resource-group", "workshop"]), 0)
            actual = (root / ".env").read_bytes().decode()
            expected_values = [
                self.project["properties"]["endpoints"]["AI Foundry API"],
                self.project["id"],
                "https://foundry.openai.azure.com/",
                self.responses[3][0]["id"],
                "https://workshop-search.search.windows.net",
            ]
            expected = template.splitlines(keepends=True)
            for index, (key, value) in enumerate(zip(create_env.KEYS, expected_values), 1):
                expected[index] = f'{key}="{value}"\r\n'
            self.assertEqual(actual, "".join(expected))
            self.assertNotIn("test-secret", captured.getvalue())
            if os.name != "nt":
                self.assertEqual((root / ".env").stat().st_mode & 0o777, 0o600)

            with (
                patch.object(create_env, "ROOT", root),
                patch.object(create_env, "azure_cli_command", return_value=["az"]),
                patch.object(create_env, "az_json", side_effect=self.responses),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                self.assertEqual(
                    create_env.main(["--resource-group", "workshop"]), 0,
                )
            self.assertEqual((root / ".env").read_bytes().decode(), actual)

    def test_rebuilds_existing_env_from_current_template_defaults(self):
        for newline in ("\n", "\r\n"):
            with self.subTest(newline=repr(newline)), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                output = root / ".env"
                original = newline.join((
                    "# My workshop",
                    'AZURE_STORAGE_CONNECTION_STRING="keep-existing-storage-value"',
                    "AZURE_SEARCH_ENDPOINT=https://custom.search.windows.net",
                    'KNOWLEDGE_BASE_NAME="custom-kb"',
                    '  AZURE_OPENAI_ENDPOINT = "https://old.openai.azure.com"',
                    "CUSTOM_SETTING=keep-me",
                ))
                output.write_bytes(original.encode())
                template = newline.join((
                    "# Template defaults",
                    'AZURE_STORAGE_CONNECTION_STRING=""',
                    "AZURE_STORAGE_CONTAINER_NAME=shared-articles",
                    "KNOWLEDGE_BASE_NAME=default-kb",
                    "NEW_SETTING=template-default",
                    *(f"{key}=placeholder" for key in create_env.KEYS),
                    "",
                ))
                (root / "env.example").write_bytes(template.encode())
                values = dict.fromkeys(create_env.KEYS, "new-value")
                with (
                    patch.object(create_env, "ROOT", root),
                    patch.object(create_env, "azure_cli_command", return_value=["az"]),
                    patch.object(create_env, "discover_values", return_value=values),
                    contextlib.redirect_stdout(io.StringIO()) as captured,
                ):
                    self.assertEqual(create_env.main(["--resource-group", "workshop"]), 0)
                expected = template
                for key in create_env.KEYS:
                    expected = expected.replace(f"{key}=placeholder", f'{key}="new-value"')
                self.assertEqual(output.read_bytes().decode(), expected)
                self.assertIn("Updated", captured.getvalue())

    def test_missing_or_invalid_template_leaves_existing_env_unchanged(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            output = root / ".env"
            original = b"KEEP=existing\n"
            output.write_bytes(original)
            for template in (None, "FOUNDRY_PROJECT_ENDPOINT=\n"):
                if template is not None:
                    (root / "env.example").write_text(template, encoding="utf-8")
                with (
                    self.subTest(template=template),
                    patch.object(create_env, "ROOT", root),
                    patch.object(create_env, "azure_cli_command") as cli,
                    contextlib.redirect_stderr(io.StringIO()),
                ):
                    self.assertEqual(create_env.main(["--resource-group", "workshop"]), 1)
                    cli.assert_not_called()
                self.assertEqual(output.read_bytes(), original)

    def test_run_passes_generated_environment_to_real_child_and_propagates_exit_status(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            template = "".join(f"{key}=\n" for key in create_env.KEYS)
            template += (
                "# Child environment\n"
                "CHILD_SETTING='path with spaces=a&b|$HOME # literal'\n"
                'PADDED_VALUE="  keep spaces  "\n'
                "EMPTY_VALUE=\n"
            )
            (root / "env.example").write_text(template, encoding="utf-8")
            values = dict.fromkeys(create_env.KEYS, "discovered-value")
            child_code = (
                "import json, os, pathlib, sys; "
                "pathlib.Path('child-result.json').write_text(json.dumps({"
                "'setting': os.environ['CHILD_SETTING'],"
                "'endpoint': os.environ['AZURE_SEARCH_ENDPOINT'],"
                "'padded': os.environ['PADDED_VALUE'],"
                "'empty': os.environ['EMPTY_VALUE'],"
                "'inherited': os.environ['INHERITED_SETTING'],"
                "'arguments': sys.argv[1:]"
                "}), encoding='utf-8'); sys.exit(7)"
            )
            with (
                patch.object(create_env, "ROOT", root),
                patch.object(create_env, "azure_cli_command", return_value=["az"]),
                patch.object(create_env, "discover_values", return_value=values),
                patch.dict(os.environ, {
                    "AZURE_SEARCH_ENDPOINT": "stale-parent-value",
                    "EMPTY_VALUE": "not-empty",
                    "INHERITED_SETTING": "inherited",
                }),
                contextlib.redirect_stdout(io.StringIO()),
                contextlib.redirect_stderr(io.StringIO()) as errors,
            ):
                code = create_env.main([
                    "--resource-group", "workshop", "--run", sys.executable,
                    "-c", child_code, "argument with spaces", "--child-option", "a&b",
                ])
                self.assertEqual(os.environ["AZURE_SEARCH_ENDPOINT"], "stale-parent-value")
                self.assertEqual(os.environ["EMPTY_VALUE"], "not-empty")
            self.assertEqual(code, 7)
            self.assertIn("Command exited with status 7", errors.getvalue())
            actual = json.loads((root / "child-result.json").read_text(encoding="utf-8"))
            self.assertEqual(actual, {
                "setting": "path with spaces=a&b|$HOME # literal",
                "endpoint": "discovered-value",
                "padded": "  keep spaces  ",
                "empty": "",
                "inherited": "inherited",
                "arguments": ["argument with spaces", "--child-option", "a&b"],
            })

    def test_empty_run_is_rejected_before_discovery(self):
        with (
            patch.object(create_env, "azure_cli_command") as cli,
            contextlib.redirect_stderr(io.StringIO()),
            self.assertRaises(SystemExit) as error,
        ):
            create_env.main(["--resource-group", "workshop", "--run"])
        self.assertEqual(error.exception.code, 2)
        cli.assert_not_called()

    def test_run_rejects_malformed_environment_before_writing_or_launching(self):
        for invalid in ("INVALID LINE", "BAD-NAME=value", "VALUE='unclosed", "VALUE=\0"):
            with self.subTest(invalid=invalid), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                template = "".join(f"{key}=\n" for key in create_env.KEYS) + invalid
                (root / "env.example").write_text(template, encoding="utf-8")
                (root / ".env").write_bytes(b"KEEP=existing\n")
                with (
                    patch.object(create_env, "ROOT", root),
                    patch.object(create_env, "azure_cli_command", return_value=["az"]),
                    patch.object(create_env, "discover_values", return_value=dict.fromkeys(
                        create_env.KEYS, "discovered-value",
                    )),
                    patch.object(create_env.subprocess, "run") as run,
                    contextlib.redirect_stderr(io.StringIO()),
                ):
                    self.assertEqual(create_env.main([
                        "--resource-group", "workshop", "--run", sys.executable, "-V",
                    ]), 1)
                    run.assert_not_called()
                self.assertEqual((root / ".env").read_bytes(), b"KEEP=existing\n")

    def test_run_reports_launch_errors_and_keeps_generated_file(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "env.example").write_text(
                "".join(f"{key}=\n" for key in create_env.KEYS), encoding="utf-8",
            )
            with (
                patch.object(create_env, "ROOT", root),
                patch.object(create_env, "azure_cli_command", return_value=["az"]),
                patch.object(create_env, "discover_values", return_value=dict.fromkeys(
                    create_env.KEYS, "discovered-value",
                )),
                patch.object(create_env.subprocess, "run", side_effect=FileNotFoundError(
                    "Command not found",
                )),
                contextlib.redirect_stdout(io.StringIO()),
                contextlib.redirect_stderr(io.StringIO()) as errors,
            ):
                self.assertEqual(create_env.main([
                    "--resource-group", "workshop", "--run", "missing-command",
                ]), 1)
            self.assertIn("Could not start command", errors.getvalue())
            self.assertTrue((root / ".env").is_file())

    def test_ambiguity_and_missing_resources_are_explicit(self):
        for resources in ([], [{"name": "one"}, {"name": "two"}]):
            with self.subTest(resources=resources), self.assertRaises(ValueError):
                create_env.select_resource(resources, None, "storage account", "--storage-account")
        selected = create_env.select_resource(
            [{"name": "one"}, {"name": "two"}], "TWO", "storage account", "--storage-account",
        )
        self.assertEqual(selected["name"], "two")

    def test_discovers_child_projects_and_selects_separate_model_account(self):
        self.args.openai_account = "models"
        model_account = dict(self.account, name="models", kind="OpenAI")
        self.responses[0] = [self.account, model_account]
        self.responses[2] = model_account
        with patch.object(create_env, "az_json", side_effect=self.responses) as cli:
            values = create_env.discover_values(["az"], self.args)
        self.assertEqual(values["FOUNDRY_PROJECT_RESOURCE_ID"], self.project["id"])
        self.assertEqual(cli.call_args_list[1].args[1:5], (
            "cognitiveservices", "account", "project", "list",
        ))
        self.assertEqual(cli.call_args_list[2].args[-1], "models")
        self.assertEqual(cli.call_count, 5)
        self.assertNotIn("AZURE_STORAGE_CONNECTION_STRING", values)
        self.assertEqual(
            [call.args[1:4] for call in cli.call_args_list[3:]],
            [("storage", "account", "list"), ("search", "service", "list")],
        )
        self.assertEqual(values["AZURE_STORAGE_RESOURCE_ID"], self.responses[3][0]["id"])
        self.assertEqual(values["AZURE_SEARCH_ENDPOINT"], "https://workshop-search.search.windows.net")

    def test_storage_and_search_candidates_require_selection(self):
        for index, flag, attribute in (
            (3, "--storage-account", "storage_account"),
            (4, "--search-service", "search_service"),
        ):
            responses = self.responses.copy()
            selected = responses[index][0]
            responses[index] = [selected, dict(selected, name="other")]
            with (
                self.subTest(flag=flag),
                patch.object(create_env, "az_json", side_effect=responses),
                self.assertRaisesRegex(ValueError, flag),
            ):
                create_env.discover_values(["az"], self.args)
            setattr(self.args, attribute, selected["name"])
            with patch.object(create_env, "az_json", side_effect=responses):
                values = create_env.discover_values(["az"], self.args)
            self.assertEqual(values["AZURE_STORAGE_RESOURCE_ID"], self.responses[3][0]["id"])
            setattr(self.args, attribute, None)

    def test_missing_storage_resource_id_fails_discovery(self):
        self.responses[3] = [{"name": "storage"}]
        with (
            patch.object(create_env, "az_json", side_effect=self.responses),
            self.assertRaisesRegex(ValueError, "storage account resource ID"),
        ):
            create_env.discover_values(["az"], self.args)

    def test_selects_project_by_short_or_displayed_name(self):
        projects = [
            {"name": "foundry-bootcamp/lab1"},
            {"name": "foundry-bootcamp/lab2"},
        ]
        for name in ("lab2", "foundry-bootcamp/lab2", "FOUNDRY-BOOTCAMP/LAB2"):
            with self.subTest(name=name):
                selected = create_env.select_resource(
                    projects, name, "Foundry project", "--project-name",
                )
                self.assertIs(selected, projects[1])

    def test_project_prompt_retries_and_uses_selection_for_file_and_child(self):
        second_project = dict(
            self.project,
            name="foundry/lab2",
            id=self.project["id"].replace("/helpdesk", "/lab2"),
            properties={"endpoints": {
                "AI Foundry API": "https://foundry.services.ai.azure.com/api/projects/lab2",
            }},
        )
        self.responses[1] = [self.project, second_project]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "env.example").write_text(
                "".join(f"{key}=\n" for key in create_env.KEYS), encoding="utf-8",
            )
            with (
                patch.object(create_env, "ROOT", root),
                patch.object(create_env, "azure_cli_command", return_value=["az"]),
                patch.object(create_env, "az_json", side_effect=self.responses),
                patch.object(create_env.sys.stdin, "isatty", return_value=True),
                patch("builtins.input", side_effect=["invalid", "0", "3", "2"]) as prompt,
                patch.object(create_env.subprocess, "run", return_value=subprocess.CompletedProcess(
                    [], 0,
                )) as run,
                contextlib.redirect_stdout(io.StringIO()) as output,
            ):
                self.assertEqual(create_env.main([
                    "--resource-group", "workshop", "--run", sys.executable, "-V",
                ]), 0)
            self.assertEqual(prompt.call_count, 4)
            self.assertIn("1. helpdesk", output.getvalue())
            self.assertIn("2. foundry/lab2", output.getvalue())
            self.assertIn("Enter a number from 1 to 2", output.getvalue())
            generated = create_env.parse_environment((root / ".env").read_text(encoding="utf-8"))
            self.assertEqual(generated["FOUNDRY_PROJECT_RESOURCE_ID"], second_project["id"])
            self.assertEqual(
                generated["FOUNDRY_PROJECT_ENDPOINT"],
                second_project["properties"]["endpoints"]["AI Foundry API"],
            )
            self.assertEqual(
                run.call_args.kwargs["env"]["FOUNDRY_PROJECT_RESOURCE_ID"], second_project["id"],
            )

    def test_cancelled_project_prompt_keeps_existing_env_and_does_not_run_child(self):
        self.responses[1] = [self.project, dict(self.project, name="other-project")]
        for response in ("q", EOFError(), KeyboardInterrupt()):
            with self.subTest(response=response), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                (root / "env.example").write_text(
                    "".join(f"{key}=\n" for key in create_env.KEYS), encoding="utf-8",
                )
                (root / ".env").write_bytes(b"KEEP=existing\n")
                with (
                    patch.object(create_env, "ROOT", root),
                    patch.object(create_env, "azure_cli_command", return_value=["az"]),
                    patch.object(create_env, "az_json", side_effect=self.responses),
                    patch.object(create_env.sys.stdin, "isatty", return_value=True),
                    patch("builtins.input", side_effect=[response]),
                    patch.object(create_env.subprocess, "run") as run,
                    contextlib.redirect_stdout(io.StringIO()),
                    contextlib.redirect_stderr(io.StringIO()) as errors,
                ):
                    self.assertEqual(create_env.main([
                        "--resource-group", "workshop", "--run", sys.executable, "-V",
                    ]), 1)
                    run.assert_not_called()
                self.assertIn("Selection cancelled", errors.getvalue())
                self.assertEqual((root / ".env").read_bytes(), b"KEEP=existing\n")

    def test_explicit_project_name_skips_prompt(self):
        self.args.project_name = "lab2"
        second_project = dict(self.project, name="foundry/lab2", id="selected-project-id")
        self.responses[1] = [self.project, second_project]
        with (
            patch.object(create_env, "az_json", side_effect=self.responses),
            patch("builtins.input") as prompt,
        ):
            values = create_env.discover_values(["az"], self.args)
        prompt.assert_not_called()
        self.assertEqual(values["FOUNDRY_PROJECT_RESOURCE_ID"], "selected-project-id")

    def test_ambiguous_projects_without_terminal_require_explicit_name(self):
        self.responses[1] = [self.project, dict(self.project, name="other-project")]
        with (
            patch.object(create_env, "az_json", side_effect=self.responses),
            patch.object(create_env.sys.stdin, "isatty", return_value=False),
            patch("builtins.input") as prompt,
            self.assertRaisesRegex(ValueError, "Specify --project-name"),
        ):
            create_env.discover_values(["az"], self.args)
        prompt.assert_not_called()

    def test_qualified_project_name_disambiguates_without_ignoring_account(self):
        projects = [{"name": "account-one/lab2"}, {"name": "account-two/lab2"}]
        with self.assertRaisesRegex(ValueError, "Multiple Foundry project candidates"):
            create_env.select_resource(projects, "lab2", "Foundry project", "--project-name")
        selected = create_env.select_resource(
            projects, "account-two/lab2", "Foundry project", "--project-name",
        )
        self.assertIs(selected, projects[1])
        with self.assertRaisesRegex(ValueError, "No matching Foundry project"):
            create_env.select_resource(
                projects, "wrong-account/lab2", "Foundry project", "--project-name",
            )

    def test_missing_endpoints_fail_discovery(self):
        for broken_index, broken_value in (
            (1, [dict(self.project, properties={})]),
            (2, dict(self.account, properties={})),
        ):
            responses = self.responses.copy()
            responses[broken_index] = broken_value
            with (
                self.subTest(index=broken_index),
                patch.object(create_env, "az_json", side_effect=responses) as cli,
                self.assertRaises(ValueError),
            ):
                create_env.discover_values(["az"], self.args)
            self.assertLessEqual(cli.call_count, 3)

    def test_template_requires_exactly_one_entry_per_key(self):
        template = "".join(f"{key}=\n" for key in create_env.KEYS)
        values = dict.fromkeys(create_env.KEYS, "value")
        for invalid in (
            template.replace("FOUNDRY_PROJECT_ENDPOINT=\n", ""),
            template + "FOUNDRY_PROJECT_ENDPOINT=\n",
        ):
            with self.subTest(template=invalid), self.assertRaises(ValueError):
                create_env.render_template(invalid, values)

    def test_cli_errors_and_malformed_output_are_reported(self):
        for result in (
            subprocess.CompletedProcess([], 1, "", "Access denied"),
            subprocess.CompletedProcess([], 0, "test-secret", ""),
        ):
            with (
                self.subTest(result=result),
                patch.object(create_env.subprocess, "run", return_value=result),
                self.assertRaises(ValueError) as error,
            ):
                create_env.az_json(["az"], "account", "show")
            self.assertNotIn("test-secret", str(error.exception))

    def test_cli_invocation_uses_json_and_argument_list(self):
        result = subprocess.CompletedProcess([], 0, json.dumps([self.account]), "")
        with patch.object(create_env.subprocess, "run", return_value=result) as run:
            self.assertEqual(create_env.az_json(["az"], "account", "show"), [self.account])
        self.assertEqual(run.call_args.args[0], [
            "az", "account", "show", "--only-show-errors", "--output", "json",
        ])

    def test_windows_launcher_uses_bundled_python_without_a_shell(self):
        with (
            patch.object(create_env.shutil, "which", return_value=str(Path("cli") / "wbin" / "az.cmd")),
            patch.object(create_env.Path, "is_file", return_value=True),
        ):
            command = create_env.azure_cli_command()
        self.assertEqual(command[1:], ["-IBm", "azure.cli"])
        self.assertEqual(Path(command[0]).name, "python.exe")

    def test_native_cli_launcher_and_missing_cli(self):
        with patch.object(create_env.shutil, "which", return_value="/usr/bin/az"):
            self.assertEqual(create_env.azure_cli_command(), ["/usr/bin/az"])
        with (
            patch.object(create_env.shutil, "which", return_value=None),
            self.assertRaisesRegex(ValueError, "Azure CLI was not found"),
        ):
            create_env.azure_cli_command()

    def test_discovery_failure_does_not_create_or_overwrite_env(self):
        template = "".join(f"{key}=\n" for key in create_env.KEYS)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "env.example").write_text(template, encoding="utf-8")
            output = root / ".env"
            for existing in (False, True):
                if existing:
                    output.write_text("KEEP=existing\n", encoding="utf-8")
                with (
                    self.subTest(existing=existing),
                    patch.object(create_env, "ROOT", root),
                    patch.object(create_env, "azure_cli_command", return_value=["az"]),
                    patch.object(create_env, "discover_values", side_effect=ValueError("Access denied")),
                    contextlib.redirect_stderr(io.StringIO()) as errors,
                ):
                    self.assertEqual(
                        create_env.main(["--resource-group", "workshop"]), 1,
                    )
                self.assertIn("Access denied", errors.getvalue())
                if existing:
                    self.assertEqual(output.read_text(encoding="utf-8"), "KEEP=existing\n")
                else:
                    self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
