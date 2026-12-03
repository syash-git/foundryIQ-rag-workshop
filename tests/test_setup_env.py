import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class SetupEnvironmentTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        scripts = self.root / "scripts"
        scripts.mkdir()
        for name in ("create_env.py", "load_env.py", "setup_env.ps1", "setup_env.sh"):
            shutil.copyfile(ROOT / "scripts" / name, scripts / name)
        (self.root / ".env").write_text(
            'WORKSHOP_VALUE="spaces = & $HOME; $(echo unsafe) \'quoted\'"\n'
            "WORKSHOP_EMPTY=\n",
            encoding="utf-8",
        )
        self.environment = dict(os.environ, TEST_PYTHON=sys.executable)

    def test_powershell_loads_current_shell_and_stops_on_generation_failure(self):
        powershell = shutil.which("pwsh") or shutil.which("powershell")
        if not powershell:
            self.skipTest("PowerShell is not installed")
        command = r"""
function python {
    if ($args[0] -like '*create_env.py') {
        $global:LASTEXITCODE = $env:GENERATION_STATUS -as [int]
    } else {
        & $env:TEST_PYTHON @args
    }
}
$env:WORKSHOP_VALUE = 'old'
try {
    & '.\scripts\setup_env.ps1' --resource-group test
    if ($env:GENERATION_STATUS -eq '1') { throw 'Expected wrapper failure' }
    if ($env:WORKSHOP_VALUE -ne 'spaces = & $HOME; $(echo unsafe) ''quoted''') {
        throw 'Value was not loaded literally'
    }
} catch {
    if ($env:GENERATION_STATUS -ne '1') { throw }
    if ($env:WORKSHOP_VALUE -ne 'old') { throw 'Environment changed after failure' }
}
exit 0
"""
        for status in ("0", "1"):
            with self.subTest(status=status):
                result = subprocess.run(
                    [powershell, "-NoProfile", "-NonInteractive", "-Command", command],
                    cwd=self.root, env=dict(self.environment, GENERATION_STATUS=status),
                    capture_output=True, text=True,
                )
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_bash_loads_current_shell_and_stops_on_generation_failure(self):
        bash = (
            r"C:\Program Files\Git\bin\bash.exe" if os.name == "nt"
            else shutil.which("bash")
        )
        if not bash or not Path(bash).is_file():
            self.skipTest("Bash is not installed")
        command = r"""
python() {
    case "$1" in
        *create_env.py) return "$GENERATION_STATUS" ;;
        *) "$TEST_PYTHON" "$@" ;;
    esac
}
export WORKSHOP_VALUE=old
if source scripts/setup_env.sh --resource-group test; then
    [ "$GENERATION_STATUS" = 0 ] || exit 2
    python -c "import os; assert os.environ['WORKSHOP_VALUE'] == 'spaces = & \$HOME; \$(echo unsafe) \'quoted\''; assert os.environ['WORKSHOP_EMPTY'] == ''" || exit 3
else
    [ "$GENERATION_STATUS" = 1 ] || exit 4
    [ "$WORKSHOP_VALUE" = old ] || exit 5
fi
"""
        for status in ("0", "1"):
            with self.subTest(status=status):
                result = subprocess.run(
                    [bash, "--noprofile", "--norc", "-c", command],
                    cwd=self.root, env=dict(self.environment, GENERATION_STATUS=status),
                    capture_output=True, text=True,
                )
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_parser_error_produces_no_shell_exports(self):
        (self.root / ".env").write_text("INVALID ENTRY\n", encoding="utf-8")
        for format_name in ("json", "shell"):
            with self.subTest(format=format_name):
                result = subprocess.run(
                    [sys.executable, str(self.root / "scripts" / "load_env.py"),
                     "--format", format_name],
                    capture_output=True, text=True,
                )
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout, "")
                self.assertIn("Invalid KEY=value", result.stderr)


if __name__ == "__main__":
    unittest.main()
