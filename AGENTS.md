# Working on Blood Cut Clock

These are contributor instructions. Only the checks named below run automatically when CI is available.

- [main.blood](main.blood) defines the stdin contract in Plan, the boundary arithmetic in sample and row matching in check. Keep the CLI offline. Use synthetic fixtures.
- [verify.sh](verify.sh) checks the compiler version and runs check, lint, native tests, build, example comparison and Python tests. Run `bash verify.sh` before reporting results. The [workflow](.github/workflows/verify.yml) calls it for PRs and main pushes.
- The CLI can exit successfully while reporting a mismatch. [test_clock.py](test_clock.py) compares verdicts. Review [example.txt](example.txt) whenever behavior changes.
- The artwork is generated separately. See [art instructions](docs/art.md). Keep media rendering out of normal verification.
- Review [CONTRIBUTING.md](CONTRIBUTING.md) for submission guidance.
