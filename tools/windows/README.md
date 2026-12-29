# Windows smoke check

The Windows job uses the experimental Blood 0.0.26 x86-64 archive. The Linux compatibility baseline remains 0.0.20. Follow the [Windows prerequisites](https://github.com/anomalyco/blood/blob/v0.0.26/docs/windows-bootstrap.md) for LLVM and Visual Studio C++ tools.

From the repository root in Windows PowerShell 5.1 or PowerShell 7, pass a trusted, extracted compiler.

```powershell
.\tools\windows\smoke.ps1 -Compiler C:\tools\blood\bin\blood.exe
```

Use `-CheckOnly` for check and lint without native linking. Each package runs from a fresh temporary directory with only its top-level Blood sources. The compiler can still use its normal user cache. The root package is required. Chapters and Timeline join when their directories exist. If the validator directory exists all five packages must pass. This makes the same job usable while companion changes land.

The verifier checks compiler exit codes and native output existence. It does not run the produced binaries. The separate `test-smoke.ps1` uses a valid package, an incomplete validator tree and an invalid program to test the wrapper itself.
