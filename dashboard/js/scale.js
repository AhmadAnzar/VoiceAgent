// Axis scaling for the column chart (pure, unit tested).

/**
 * Round axis labels for a column chart of whole-number counts.
 * The step is 1, 2 or 5 times a power of ten (never below 1, so counts stay whole numbers),
 * chosen so the axis has about four intervals, and the top label always reaches the data.
 * Returns { top, ticks }, with ticks running 0 .. top.
 */
export function niceTicks(max) {
  const m = Math.max(1, max);
  const rough = m / 4;
  const magnitude = 10 ** Math.floor(Math.log10(rough));
  const step = Math.max(1, [1, 2, 5, 10].map((f) => f * magnitude).find((s) => s >= rough));
  const top = Math.max(step, step * Math.ceil(m / step));
  const ticks = [];
  for (let v = 0; v <= top; v += step) ticks.push(v);
  return { top, ticks };
}
