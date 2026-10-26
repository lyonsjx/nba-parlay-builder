# Startup asset packaging

The main page previously fetched roughly 59 JavaScript modules and 18 stylesheets. Package its existing scripts into one entry and shared chunks, keeping the three dynamic tools (Advisor, Parlay Lab, Playground) separate. Concatenate the page's styles in original order, without rewriting their CSS. The data-quality widget retains its own stylesheet.

Build on Black-Box, never hoxbox:

```
npm ci --prefix tools/frontend --ignore-scripts --no-audit --no-fund
node tools/frontend/build.cjs
node tools/frontend/build.cjs --check
```

The lockfile pins esbuild 0.28.2 and npm integrity hashes. `web/startup-assets.json` is generated public application code plus original-input hashes. It contains no runtime data. CI rebuilds and compares it exactly, so changes to an input require rebuilding before release. The original source files remain authoritative and readable. esbuild's [bundling and splitting API](https://esbuild.github.io/api/#splitting) preserves separate lazy modules; no runtime compiler or package installation is needed in production.

`startup_assets.py` validates every recorded source hash before exposing the artifact's virtual JavaScript/CSS paths. It declines missing, malformed or stale records, retaining the original HTML/module graph. HTML replacement requires every expected script/style tag. Inline modules occupy their original order after injected diagnostics and before subsequent page modules. Bundled chunks share module instances, CSS order stays unchanged, and the Playground worker resolves relative to the same web root. Other pages continue to use their original entrypoints.

The artifact participates in the asset revision. A changed build cannot serve new bytes under an old immutable URL. The original graph supplies the fallback; the runtime never repairs/rebuilds the installation or fetches packages. Virtual files avoid leaving obsolete hashed chunk files in the source tree across releases. Full release/source guards, frozen authorities and original source integrity remain required.

Operational evidence and matched before/after measurements are retained in ignored `reports/startup-bundles/`. Live results are observations under varying workload; local controlled measurements are reported separately. This changes transport packaging, not forecasts, optimizer objectives, freshness, prices, betting selections, or database schemas.
