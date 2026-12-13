# PackShift

Packaging design workspace. Open the studio to size a regular slotted carton from product measurements.

```bash
npm install
npm run dev
```

Start from Overview and choose Create Packaging or Redesign Packaging. The forms
start blank; **Try a sample** loads the existing ceramic mug example. The last
generated carton is available until the page is refreshed.

- Use the proposed board presets for carton drawings and cost estimates. A
  proposed material that isn't in the catalogue gets an inside-size estimate
  only; the engine does not have the properties to model a carton for it.
- Custom current-box materials go to the existing optimisation API as entered.
  Use inside measurements when the current material isn't corrugated.
- **Cost Optimization** compares the estimated carton price with the price you
  enter. **Material Optimization** compares catalogue options and can prioritise
  cost or material use; material use is not a carbon or sustainability score.

Run `npm test`, `npm run lint`, and `npm run build` to check changes (same steps as
CI). Material comparisons use the FastAPI service; Vite proxies `/api` to port
8000 locally. Deploy and Groq setup: [`docs/DEPLOYMENT.md`](../docs/DEPLOYMENT.md).
