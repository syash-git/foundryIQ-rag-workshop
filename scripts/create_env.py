"""Generate the workshop .env using Azure CLI and optionally run a command with it."""

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
KEYS = (
    "FOUNDRY_PROJECT_ENDPOINT",
    "FOUNDRY_PROJECT_RESOURCE_ID",
    "AZURE_OPENAI_ENDPOINT",
    "AZURE_STORAGE_RESOURCE_ID",
    "AZURE_SEARCH_ENDPOINT",
)


def azure_cli_command():
    executable = shutil.which("az")
    if not executable:
        raise ValueError("Azure CLI was not found. Install it and run az login first.")
    if Path(executable).suffix.lower() in (".cmd", ".bat"):
        # Avoid cmd.exe interpreting resource names as shell syntax.
        python = Path(executable).resolve().parent.parent / "python.exe"
        if not python.is_file():
            raise ValueError(
                "Cannot locate Azure CLI's bundled python.exe. "
                "Install Azure CLI using the Windows installer."
            )
        return [str(python), "-IBm", "azure.cli"]
    return [executable]


def az_json(command, *args):
    result = subprocess.run(
        [*command, *args, "--only-show-errors", "--output", "json"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    if result.returncode:
        detail = result.stderr.strip()
        raise ValueError(f"Azure CLI failed ({' '.join(args[:3])}). {detail}")
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError:
        raise ValueError("Azure CLI returned invalid JSON; no file was written.") from None


def select_resource(resources, name, label, flag, prompt=False):
    matches = [
        resource for resource in resources
        if name is None or name.lower() in (
            resource["name"].lower(),
            resource["name"].rsplit("/", 1)[-1].lower(),
        )
    ]
    if not matches:
        raise ValueError(f"No matching {label} found. Check the resource group and {flag}.")
    if len(matches) != 1:
        if prompt and sys.stdin.isatty():
            print(f"Multiple {label} candidates:")
            for number, resource in enumerate(matches, 1):
                print(f"  {number}. {resource['name']}")
                if resource.get("id"):
                    print(f"     {resource['id']}")
            guidance = f"Enter a number from 1 to {len(matches)}, or q to cancel."
            while True:
                try:
                    choice = input(f"Select a {label} (1-{len(matches)}, q to cancel): ").strip()
                except (EOFError, KeyboardInterrupt):
                    raise ValueError("Selection cancelled; no file was written.") from None
                if choice.lower() == "q":
                    raise ValueError("Selection cancelled; no file was written.")
                try:
                    selection = int(choice)
                except ValueError:
                    print(guidance)
                    continue
                if 1 <= selection <= len(matches):
                    return matches[selection - 1]
                print(guidance)
        names = ", ".join(resource["name"] for resource in matches)
        raise ValueError(f"Multiple {label} candidates: {names}. Specify {flag}.")
    return matches[0]


def required_text(value, label):
    if not isinstance(value, str) or not value.strip() or any(
        char in value for char in '\r\n"'
    ):
        raise ValueError(f"Missing or invalid {label}; no file was written.")
    return value


def discover_values(command, args):
    scope = ["--resource-group", args.resource_group]
    accounts = az_json(command, "cognitiveservices", "account", "list", *scope)
    foundry_accounts = [
        account for account in accounts if account.get("kind") == "AIServices"
    ]
    if args.foundry_account:
        foundry_accounts = [
            select_resource(
                foundry_accounts, args.foundry_account,
                "Foundry account", "--foundry-account",
            )
        ]
    projects = []
    for account in foundry_accounts:
        children = az_json(
            command, "cognitiveservices", "account", "project", "list",
            *scope, "--name", account["name"],
        )
        projects.extend(children)
    project = select_resource(
        projects, args.project_name, "Foundry project", "--project-name",
        prompt=args.project_name is None,
    )
    project_properties = project.get("properties") or {}
    project_endpoint = required_text(
        (project_properties.get("endpoints") or {}).get("AI Foundry API"),
        "Foundry project AI Foundry API endpoint",
    )
    project_id = required_text(project.get("id"), "Foundry project resource ID")

    model_accounts = [
        account for account in accounts if account.get("kind") in ("AIServices", "OpenAI")
    ]
    model_account = select_resource(
        model_accounts, args.openai_account, "model-hosting account", "--openai-account",
    )
    model_account = az_json(
        command, "cognitiveservices", "account", "show",
        *scope, "--name", model_account["name"],
    )
    model_properties = model_account.get("properties") or {}
    openai_endpoint = required_text(
        (model_properties.get("endpoints") or {}).get("OpenAI Language Model Instance API"),
        "OpenAI Language Model Instance API endpoint",
    )

    storage_accounts = az_json(command, "storage", "account", "list", *scope)
    storage = select_resource(
        storage_accounts, args.storage_account, "storage account", "--storage-account",
    )
    storage_id = required_text(storage.get("id"), "storage account resource ID")

    search_services = az_json(command, "search", "service", "list", *scope)
    search = select_resource(
        search_services, args.search_service, "Search service", "--search-service",
    )
    search_name = required_text(search.get("name"), "Search service name")
    search_endpoint = f"https://{search_name}.search.windows.net"

    return dict(zip(KEYS, (
        project_endpoint, project_id, openai_endpoint, storage_id, search_endpoint,
    )))


def render_template(template, values):
    for key in KEYS:
        pattern = re.compile(rf"^([ \t]*{key}[ \t]*=)[^\r\n]*", re.MULTILINE)
        count = len(pattern.findall(template))
        if count != 1:
            raise ValueError(f"env.example must contain exactly one {key}= entry.")
        template = pattern.sub(lambda match: f'{match[1]}"{values[key]}"', template)
    return template


def parse_environment(content):
    variables = {}
    for number, line in enumerate(content.splitlines(), 1):
        entry = line.strip()
        if not entry or entry.startswith("#"):
            continue
        name, separator, value = entry.partition("=")
        name = name.strip()
        if not separator or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
            raise ValueError(f"Invalid KEY=value entry on environment line {number}.")
        value = value.strip()
        if value.startswith(("'", '"')):
            if len(value) < 2 or value[-1] != value[0]:
                raise ValueError(f"Unmatched quote on environment line {number}.")
            value = value[1:-1]
        if "\0" in value:
            raise ValueError(f"Invalid null character on environment line {number}.")
        variables[name] = value
    return variables


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--resource-group", required=True, help="Existing workshop resource group")
    parser.add_argument("--foundry-account", help="Select a Foundry account when ambiguous")
    parser.add_argument(
        "--project-name",
        help="Foundry project short name or account/project name (otherwise prompts if needed)",
    )
    parser.add_argument("--openai-account", help="Select the account hosting the OpenAI models")
    parser.add_argument("--storage-account", help="Select a storage account when ambiguous")
    parser.add_argument("--search-service", help="Select a Search service when ambiguous")
    parser.add_argument(
        "--run", nargs=argparse.REMAINDER, metavar="COMMAND",
        help="After generation, run a command with all generated variables (must be last)",
    )
    args = parser.parse_args(argv)
    if args.run is not None and not args.run:
        parser.error("--run requires a command and must follow all setup options")
    output = ROOT / ".env"
    try:
        existing = output.exists()
        source_path = ROOT / "env.example"
        with source_path.open(encoding="utf-8", newline="") as source:
            template = source.read()
        # Validate the source before requesting any credentials.
        render_template(template, dict.fromkeys(KEYS, ""))
        values = discover_values(azure_cli_command(), args)
        content = render_template(template, values)
        if args.run is not None:
            environment = os.environ.copy()
            environment.update(parse_environment(content))
        flags = os.O_WRONLY | (os.O_TRUNC if existing else os.O_CREAT | os.O_EXCL)
        descriptor = os.open(output, flags, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="") as target:
            target.write(content)
    except (OSError, ValueError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    action = "Updated" if existing else "Created"
    print(
        f"{action} {output} from env.example. Populated the five Azure resource "
        "settings; all other values reset to template defaults.",
        flush=True,
    )
    if args.run is not None:
        try:
            result = subprocess.run(args.run, cwd=ROOT, env=environment, check=False)
        except (OSError, ValueError) as error:
            print(f"Error: Could not start command: {error}", file=sys.stderr)
            return 1
        if result.returncode:
            print(f"Error: Command exited with status {result.returncode}.", file=sys.stderr)
        return result.returncode if result.returncode >= 0 else 128 - result.returncode
    return 0


if __name__ == "__main__":
    sys.exit(main())
