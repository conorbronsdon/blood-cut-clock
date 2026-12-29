# Contributing

A useful bug report can be seven frames long. Start with [example.json](example.json), remove the unrelated plan, and show which boundary you expected. Use invented data. Keep customer timelines, file paths and recordings out of issues, tests and logs.

Search open issues and PRs before starting. For a change to the JSON format, exit status or rounding rule, describe the compatibility impact in an issue first.

1. Follow the [build instructions](README.md#try-a-one-sample-error).
2. Add a failing case. Use [main_tests.blood](main_tests.blood) for a boundary calculation or [test_clock.py](test_clock.py) and [test_joins.py](test_joins.py) for CLI behavior. Include a case that should still pass.
3. Run `bash verify.sh` from the root with Python 3.12 on the path. Report the Blood version, platform and any skipped checks in your PR.

Keep the Python oracle independent of the Blood calculation. Explain how you verified any generated changes. Submit only work you can share under the [MIT license](LICENSE).
