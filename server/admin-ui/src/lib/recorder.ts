// Record from the browser microphone and return a 16 kHz WAV.
import { downsample, encodeWav, peakDb } from "./wav";

export function browserMicAvailable(): boolean {
  return typeof navigator !== "undefined" && !!navigator.mediaDevices?.getUserMedia && window.isSecureContext;
}

export interface Recording {
  stop: () => Promise<Blob>;
  cancel: () => void;
}

export async function startRecording(onLevel: (db: number) => void, maxSeconds = 6): Promise<Recording> {
  const stream = await navigator.mediaDevices.getUserMedia({
    audio: { channelCount: 1, echoCancellation: false, noiseSuppression: false, autoGainControl: false },
  });
  const ctx = new AudioContext();
  const source = ctx.createMediaStreamSource(stream);
  // ScriptProcessor is deprecated but universally supported and fine for short takes.
  const node = ctx.createScriptProcessor(4096, 1, 1);
  const chunks: Float32Array[] = [];
  let resolveStop: (() => void) | null = null;
  const limit = window.setTimeout(() => resolveStop?.(), maxSeconds * 1000);

  node.onaudioprocess = (e) => {
    const data = new Float32Array(e.inputBuffer.getChannelData(0));
    chunks.push(data);
    onLevel(peakDb(data));
  };
  source.connect(node);
  node.connect(ctx.destination);

  const teardown = () => {
    window.clearTimeout(limit);
    node.disconnect();
    source.disconnect();
    stream.getTracks().forEach((t) => t.stop());
    void ctx.close();
  };

  const finished = new Promise<void>((resolve) => (resolveStop = resolve));
  return {
    stop: async () => {
      resolveStop?.();
      await finished;
      teardown();
      const total = chunks.reduce((n, c) => n + c.length, 0);
      const all = new Float32Array(total);
      let offset = 0;
      for (const c of chunks) {
        all.set(c, offset);
        offset += c.length;
      }
      return encodeWav(downsample(all, ctx.sampleRate));
    },
    cancel: teardown,
  };
}
