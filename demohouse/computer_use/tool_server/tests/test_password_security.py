import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from pydantic import ValidationError


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from tools import password as password_module
from tools.computer import ChangePasswordRequest
from tools.password import change_password


def make_admin_ctypes():
    shell32 = SimpleNamespace(IsUserAnAdmin=Mock(return_value=1))
    return SimpleNamespace(windll=SimpleNamespace(shell32=shell32))


class ChangePasswordExecutionTests(unittest.IsolatedAsyncioTestCase):
    async def test_runs_net_user_with_argv_list_and_shell_disabled(self):
        completed = SimpleNamespace(returncode=0, stdout="", stderr="")

        with patch.object(password_module, "ctypes", make_admin_ctypes()), patch.object(
            password_module.subprocess, "run", return_value=completed
        ) as run:
            result = await change_password("alice", "P@ssw0rd-1")

        run.assert_called_once_with(
            ["net", "user", "alice", "P@ssw0rd-1"],
            shell=False,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result["Result"]["returncode"], 0)

    async def test_keeps_shell_metacharacters_inside_a_single_argument(self):
        completed = SimpleNamespace(returncode=0, stdout="", stderr="")
        payload = "x & echo INJECTED > C:\\proof.txt"

        with patch.object(password_module, "ctypes", make_admin_ctypes()), patch.object(
            password_module.subprocess, "run", return_value=completed
        ) as run:
            await change_password("alice", payload)

        args, kwargs = run.call_args
        self.assertEqual(args[0], ["net", "user", "alice", payload])
        self.assertFalse(kwargs["shell"])

    async def test_returns_structured_result_on_command_failure(self):
        completed = SimpleNamespace(
            returncode=2, stdout="", stderr="The user name could not be found."
        )

        with patch.object(password_module, "ctypes", make_admin_ctypes()), patch.object(
            password_module.subprocess, "run", return_value=completed
        ):
            result = await change_password("alice", "P@ssw0rd-1")

        self.assertEqual(result["Result"]["returncode"], 2)
        self.assertIn("could not be found", result["Result"]["stderr"])

    async def test_returns_error_when_command_execution_fails(self):
        with patch.object(password_module, "ctypes", make_admin_ctypes()), patch.object(
            password_module.subprocess,
            "run",
            side_effect=FileNotFoundError("net not found"),
        ):
            result = await change_password("alice", "P@ssw0rd-1")

        self.assertIn("net not found", result["Result"]["error"])


class ChangePasswordRequestValidationTests(unittest.TestCase):
    def test_accepts_valid_username_and_password(self):
        request = ChangePasswordRequest(Username="alice_01", NewPassword="P@ssw0rd-1")
        self.assertEqual(request.username, "alice_01")
        self.assertEqual(request.new_password, "P@ssw0rd-1")

    def test_rejects_username_with_shell_metacharacters(self):
        for payload in ["alice & calc", "alice|whoami", "alice;id", "alice>file", "a\nb"]:
            with self.assertRaises(ValidationError, msg=payload):
                ChangePasswordRequest(Username=payload, NewPassword="P@ssw0rd-1")

    def test_rejects_empty_or_overlong_username(self):
        for payload in ["", "a" * 21]:
            with self.assertRaises(ValidationError, msg=payload):
                ChangePasswordRequest(Username=payload, NewPassword="P@ssw0rd-1")

    def test_rejects_password_with_shell_metacharacters(self):
        for payload in [
            "x & echo INJECTED",
            "x|whoami",
            "x>file",
            "x<file",
            "x^y",
            'x"y',
            "x%PATH%",
            "x!y",
            "x\ny",
        ]:
            with self.assertRaises(ValidationError, msg=payload):
                ChangePasswordRequest(Username="alice", NewPassword=payload)

    def test_rejects_empty_or_overlong_password(self):
        for payload in ["", "a" * 128]:
            with self.assertRaises(ValidationError, msg=payload):
                ChangePasswordRequest(Username="alice", NewPassword=payload)


if __name__ == "__main__":
    unittest.main()
