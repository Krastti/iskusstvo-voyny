// Two original one-shots. The short ochre burst has a sharp crack and drum-like
// body. The violet burst starts with a glassy sweep and rolls twice into a long
// low tail. No remote files or oscillators per particle/frame.
export type Impact = "sun" | "fusion";

export function impactSample(kind: Impact, rate: number) {
  const violet = kind === "fusion";
  const data = new Float32Array(Math.round(rate * (violet ? 2.85 : 1.48)));
  let seed = violet ? 5479 : 3141, low = 0, body = 0, phase = 0;
  const a = 1 - Math.exp(-2 * Math.PI * 135 / rate);
  const b = 1 - Math.exp(-2 * Math.PI * (violet ? 640 : 1130) / rate);
  for (let i=0; i<data.length; ++i) {
    seed = (Math.imul(seed,1664525) + 1013904223) >>> 0;
    const t = i / rate, hiss = seed / 2147483648 - 1;
    low += a * (hiss - low);
    body += b * (hiss - body);
    phase += 2 * Math.PI * ((violet ? 41 : 66) + 122 * Math.exp(-15 * t)) / rate;
    const thump = Math.sin(phase) * .26 + 2.5 * low;
    const tail = Math.exp(-(violet ? 2.4 : 4.1) * t);
    const swell = violet ? 1 + .88 * Math.sin(13*t)**6 : 1;
    const onset = violet ? .20*Math.sin(2*Math.PI*(960*t-460*t*t))*Math.exp(-7*t) : 0;
    const mix = thump * swell * tail + onset + 1.25 * body * Math.exp(-5*t) + .43*hiss*Math.exp(-32*t);
    const fade = Math.min(1, i / (rate*.003), (data.length-1-i) / (rate*.05));
    data[i] = Math.tanh(mix * 1.35) * fade * .51;
  }
  return data;
}
