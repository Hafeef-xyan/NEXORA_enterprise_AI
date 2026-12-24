/** One recording from the microphone, as the WAV the API takes. */

export const SAMPLE_RATE = 16_000;

export interface Recording {
  /** Stop, and get what was said. */
  finish: () => Promise<Blob>;
  /** Stop, and forget it. */
  cancel: () => void;
}

export async function startRecording(): Promise<Recording> {
  const stream = await navigator.mediaDevices.getUserMedia({
    audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true },
  });
  // Turns off the browser's "in use" sign as well.
  const release = () => stream.getTracks().forEach((track) => track.stop());
  try {
    const recorder = new MediaRecorder(stream);
    const chunks: Blob[] = [];
    recorder.ondataavailable = (event) => chunks.push(event.data);
    const stopped = new Promise<void>((resolve) => {
      recorder.onstop = () => {
        release();
        resolve();
      };
    });
    const stop = () => {
      if (recorder.state !== "inactive") recorder.stop();
      return stopped;
    };
    recorder.start();
    return {
      finish: async () => {
        await stop();
        return toWav(new Blob(chunks, { type: recorder.mimeType }));
      },
      cancel: () => void stop(),
    };
  } catch (error) {
    release();
    throw error;
  }
}

/** Decoded here, so the server only ever reads plain samples. */
async function toWav(recorded: Blob): Promise<Blob> {
  // Decoding resamples to the context's rate.
  const context = new OfflineAudioContext(1, 1, SAMPLE_RATE);
  const audio = await context.decodeAudioData(await recorded.arrayBuffer());
  const channels = Array.from({ length: audio.numberOfChannels }, (_, index) =>
    audio.getChannelData(index),
  );
  const mono = new Float32Array(audio.length);
  for (const channel of channels) {
    for (let i = 0; i < mono.length; i++) mono[i]! += channel[i]! / channels.length;
  }
  return wavFrom(mono);
}

/** 16-bit mono WAV. */
export function wavFrom(samples: Float32Array): Blob {
  const size = samples.length * 2;
  const view = new DataView(new ArrayBuffer(44 + size));
  const text = (at: number, value: string) =>
    [...value].forEach((char, index) => view.setUint8(at + index, char.charCodeAt(0)));
  text(0, "RIFF");
  view.setUint32(4, 36 + size, true);
  text(8, "WAVEfmt ");
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true); // PCM
  view.setUint16(22, 1, true); // mono
  view.setUint32(24, SAMPLE_RATE, true);
  view.setUint32(28, SAMPLE_RATE * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  text(36, "data");
  view.setUint32(40, size, true);
  samples.forEach((sample, index) => {
    const value = Math.max(-1, Math.min(1, sample));
    view.setInt16(44 + index * 2, value * (value < 0 ? 0x8000 : 0x7fff), true);
  });
  return new Blob([view.buffer], { type: "audio/wav" });
}
