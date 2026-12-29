import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from podcast_mcp_core import (  # noqa: E402
    EXE_NAME,
    MAX_PAYLOAD,
    MAX_PLANS,
    TOOLS,
    ValidatorError,
    encode_plans,
    parse_verdicts,
    resolve_binary,
    run_validator,
)


def make_root(tmp, names=("caption",)):
    root = Path(tmp).resolve()
    for name in names:
        (root / name).mkdir()
        exe = root / name / EXE_NAME
        exe.write_bytes(b"")
        exe.chmod(0o755)
    return root


class FakeRunner:
    def __init__(self, code=0, out=b"ok\n", err=b""):
        self.result = (code, out, err)
        self.calls = []

    def __call__(self, argv, payload, timeout):
        self.calls.append((argv, payload, timeout))
        return self.result


class EncodeTests(unittest.TestCase):
    def test_rejects_bad_shapes(self):
        bad = [
            [],
            {},
            "x",
            None,
            [1],
            [[]],
            [{}, "a"],
            [{1: 2}],
            [{"a": float("nan")}],
            [{"a": float("inf")}],
            [{"a": object()}],
            [{"a": {1, 2}}],
            [{"a": [[[[[[[1]]]]]]]}],
        ]
        for plans in bad:
            with self.subTest(plans=repr(plans)):
                with self.assertRaises(ValidatorError):
                    encode_plans(plans)

    def test_rejects_oversize(self):
        with self.assertRaises(ValidatorError):
            encode_plans([{}] * (MAX_PLANS + 1))
        with self.assertRaises(ValidatorError):
            encode_plans([{"s": "x" * MAX_PAYLOAD}])

    def test_accepts_small_batch(self):
        self.assertEqual(encode_plans([{"a": 1}]), b'[{"a":1}]')


class SchemaTests(unittest.TestCase):
    def test_strict_fields(self):
        from schema import check_record

        for obj in (
            {"x": True},
            {"x": 1.0},
            {"x": 2**63},
            {"x": "1"},
            {"x": 1, "path": "external"},
            {},
        ):
            with self.assertRaises(ValueError):
                check_record(obj, "x")
        with self.assertRaises(ValueError):
            check_record({"cues": [{"start": 1}]}, "cues")
        check_record({"x": -(2**63)}, "x")


class ParseTests(unittest.TestCase):
    def test_accepts_mixed_verdicts(self):
        v = parse_verdicts(b"ok\nplan 1: bad cue\n", 2)
        self.assertEqual([x["ok"] for x in v], [True, False])
        self.assertEqual(v[1]["message"], "plan 1: bad cue")

    def test_rejects_malformed_output(self):
        cases = {
            "missing verdict": (b"ok\n", 2),
            "extra verdict": (b"ok\nok\n", 1),
            "no output": (b"", 1),
            "no trailing newline": (b"ok", 1),
            "blank line": (b"ok\n\n", 2),
            "crlf": (b"ok\r\n", 1),
            "uppercase ok": (b"OK\n", 1),
            "padded ok": (b"ok \n", 1),
            "ok prefix": (b"ok: maybe\n", 1),
            "empty batch text": (b"empty batch\n", 1),
            "bad utf8": (b"\xff\n", 1),
            "control char": (b"a\x1bb\n", 1),
            "long line": (b"x" * 1000 + b"\n", 1),
            "huge output": (b"ok\n" * 40000, 40000),
            "not bytes": ("ok\n", 1),
        }
        for label, (data, count) in cases.items():
            with self.subTest(label):
                with self.assertRaises(ValidatorError):
                    parse_verdicts(data, count)


class BinaryTests(unittest.TestCase):
    def test_relative_or_missing_root(self):
        for root in ("", "relative/dir", None, 5):
            with self.assertRaises(ValidatorError):
                resolve_binary(root, "caption")
        with self.assertRaises(ValidatorError):
            resolve_binary(Path(tempfile.gettempdir()) / "no-such-root-xyz", "caption")

    def test_missing_binary_and_unknown_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(tmp)
            with self.assertRaises(ValidatorError):
                resolve_binary(root, "clip")
            for name in ("../caption", "caption/..", "other", ""):
                with self.assertRaises(ValidatorError):
                    resolve_binary(root, name)

    def test_symlink_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(tmp, names=())
            (root / "caption").mkdir()
            target = root / "real"
            target.write_bytes(b"")
            target.chmod(0o755)
            try:
                os.symlink(target, root / "caption" / EXE_NAME)
            except (OSError, NotImplementedError):
                self.skipTest("symlinks unavailable")
            with self.assertRaises(ValidatorError):
                resolve_binary(root, "caption")

    def test_directory_instead_of_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / "caption" / EXE_NAME).mkdir(parents=True)
            with self.assertRaises(ValidatorError):
                resolve_binary(root, "caption")


class RunTests(unittest.TestCase):
    def test_allowlist_is_exactly_five(self):
        self.assertEqual(
            set(TOOLS.values()), {"caption", "clip", "podcast", "audio", "sponsor"}
        )

    def test_unknown_tool_and_bad_timeout(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(tmp)
            for tool in ("validate_shell", "../x", "", None, "caption"):
                with self.assertRaises(ValidatorError):
                    run_validator(tool, [{}], root, runner=FakeRunner())
            for t in (0, -1, 31, True, "x", None):
                with self.assertRaises(ValidatorError):
                    run_validator(
                        "validate_caption", [{}], root, timeout=t, runner=FakeRunner()
                    )

    def test_rejection_paths_do_not_spawn(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(tmp)
            runner = FakeRunner()
            with self.assertRaises(ValidatorError):
                run_validator("validate_caption", [], root, runner=runner)
            with self.assertRaises(ValidatorError):
                run_validator("validate_clip", [{}], root, runner=runner)
            self.assertEqual(runner.calls, [])

    def test_nonzero_exit_stderr_and_bad_output_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(tmp)
            for runner in (
                FakeRunner(code=1),
                FakeRunner(code=-9),
                FakeRunner(err=b"warn"),
                FakeRunner(out=b""),
                FakeRunner(out=b"ok\nok\n"),
            ):
                with self.assertRaises(ValidatorError):
                    run_validator("validate_caption", [{}], root, runner=runner)

    def test_runner_timeout_propagates(self):
        def slow(argv, payload, timeout):
            raise ValidatorError("validator timed out")

        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValidatorError):
                run_validator("validate_caption", [{}], make_root(tmp), runner=slow)

    def test_success_uses_only_fixed_argv(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(tmp)
            runner = FakeRunner(out=b"ok\nplan 1: late\n")
            result = run_validator(
                "validate_caption", [{"a": 1}, {"a": 2}], root, runner=runner
            )
            argv, payload, timeout = runner.calls[0]
            self.assertEqual(argv, [str(root / "caption" / EXE_NAME)])
            self.assertEqual(payload, b'[{"a":1},{"a":2}]')
            self.assertFalse(result["accepted"])
            self.assertEqual(result["count"], 2)

    def test_server_module_imports_without_sdk(self):
        import podcast_mcp_server  # must not import mcp at module load

        self.assertTrue(callable(podcast_mcp_server.build_server))


if __name__ == "__main__":
    unittest.main()
