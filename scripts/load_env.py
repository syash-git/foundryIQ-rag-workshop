"""Format the generated environment for the shell setup wrappers."""

import argparse
import json
import shlex
import sys

from create_env import ROOT, parse_environment


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--format", choices=("json", "shell"), required=True)
    args = parser.parse_args()
    try:
        variables = parse_environment((ROOT / ".env").read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    if args.format == "json":
        print(json.dumps(variables))
    else:
        for name, value in variables.items():
            print(f"export {name}={shlex.quote(value)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
