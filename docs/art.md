# Regenerate the artwork

[cover.cjs](cover.cjs) draws the clock, waveform and playhead as SVG frames. The waveform is an illustration. The generated [social preview](social-preview.png) is 1280 × 640. The [banner](banner.gif) loops every six seconds. The typography and palette take inspiration from [blood-mcp](https://github.com/AndreaGriffiths11/blood-mcp).

For the artwork only, use Node 22, FFmpeg and the Impact and Consolas system fonts. The renderer can also use Anton and DejaVu Sans Mono. Font substitutions affect the output. From the repository root in Bash, install the renderer outside the checkout and run the drawing script.

```sh
tools=$(mktemp -d)
npm install --prefix "$tools" --ignore-scripts --no-fund --no-audit @resvg/resvg-js@2.6.2
NODE_PATH="$tools/node_modules" node docs/cover.cjs
```

Pass `--still` to regenerate just the PNG. For a separate terminal recording, build the checker on Linux, install [VHS](https://github.com/charmbracelet/vhs) and its dependencies, then run `vhs docs/demo.tape` from the repository root. Compare the verdicts with [example.txt](../example.txt).
