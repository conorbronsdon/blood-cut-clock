# Linux setup

Tested with Ubuntu 24.04 x86-64 under WSL2. Start in a checkout of this repository. Install Clang 18, curl and Python 3.12 from your distribution. The checker itself does not use Python.

Download the [Blood 0.0.20 release](https://github.com/anomalyco/blood/releases/tag/v0.0.20) into a temporary directory. Run these commands in the same Bash session. Keep the compiler and its standard library together.

```bash
tools=$(mktemp -d) &&
(
  set -u
  cd "$tools" || exit 1
  curl -fsSL --retry 3 https://github.com/anomalyco/blood/releases/download/v0.0.20/blood-0.0.20-linux-x86_64.tar.gz -o blood.tgz || exit 1
  echo '84c56ebaf9043debfb346ecb1e1463bfe58f95ad533884f2b26b890d7d7d91c7  blood.tgz' | sha256sum --check - || exit 1
  tar -xzf blood.tgz
) && export PATH="$tools:/usr/lib/llvm-18/bin:$PATH"
```

Stop if verification failed. Check that `blood --version` shows 0.0.20 and `clang --version` shows 18, then run `bash verify.sh`. It leaves a local executable named `cut-clock`.

## Check a batch

For a build step, run `./cut-clock --strict < plans.json`. Add `--json` to collect [structured diagnostics](../README.md#ci-and-json-diagnostics). The intentional error in example.json produces exit status 1.

This example requires the number of input plans to match the number of verdicts. It fails if the checker exits unsuccessfully or if any plan has a mismatch. It uses Python only to handle the batch and process status.

```bash
python3 - example.json <<'PY'
import json
import subprocess
import sys
from pathlib import Path

data = Path(sys.argv[1]).read_bytes()
plans = json.loads(data)
if not isinstance(plans, list) or not plans:
    raise SystemExit("expected a nonempty list")
result = subprocess.run(["./cut-clock"], input=data, stdout=subprocess.PIPE, check=True)
sys.stdout.buffer.write(result.stdout)
if result.stdout != b"ok\n" * len(plans):
    raise SystemExit(1)
PY
```

The supplied example deliberately exits 1 here. Change the second plan's second audio result start from 3204 to 3203 in a copy and run the snippet with that filename. The two lines should then both say `ok` and the snippet should exit 0. The checker trusts its input and loads it all into memory.
