// @vitest-environment node
import { downsample, encodeWav, peakDb } from "../lib/wav";

describe("wav encoding", () => {
  it("writes a valid 16 kHz mono PCM header", async () => {
    const blob = encodeWav(new Float32Array([0, 0.5, -0.5, 1]));
    const view = new DataView(await blob.arrayBuffer());
    const tag = (o: number) => String.fromCharCode(...[0, 1, 2, 3].map((i) => view.getUint8(o + i)));
    expect(tag(0)).toBe("RIFF");
    expect(tag(8)).toBe("WAVE");
    expect(view.getUint16(22, true)).toBe(1);
    expect(view.getUint32(24, true)).toBe(16000);
    expect(view.getUint32(40, true)).toBe(8);
    expect(view.getInt16(46, true)).toBe(Math.floor(0.5 * 0x7fff));
    expect(view.getInt16(50, true)).toBe(0x7fff);
  });

  it("downsamples 48 kHz to 16 kHz by averaging", () => {
    const out = downsample(new Float32Array([1, 1, 1, 0, 0, 0]), 48000);
    expect(Array.from(out)).toEqual([1, 0]);
  });

  it("reports peak level in dBFS", () => {
    expect(peakDb(new Float32Array([0.5, -1]))).toBeCloseTo(0);
    expect(peakDb(new Float32Array([0, 0]))).toBe(-100);
  });
});
