/** The browser's speech, faked: jsdom has none. Utterances wait in
 * `queue` until a test finishes or fails them. */
export function fakeSpeech(
  voices: ReadonlyArray<{ name: string; lang: string; localService: boolean }>,
) {
  const queue: SpeechSynthesisUtterance[] = [];
  class Utterance {
    voice: SpeechSynthesisVoice | null = null;
    lang = "";
    onend: (() => void) | null = null;
    onerror: (() => void) | null = null;
    constructor(readonly text: string) {}
  }
  const synth = Object.assign(new EventTarget(), {
    getVoices: () => voices,
    speak: (utterance: SpeechSynthesisUtterance) => void queue.push(utterance),
    // As browsers do: what was waiting reports an error.
    cancel: () => {
      for (const utterance of queue.splice(0)) utterance.onerror?.({} as never);
    },
  });
  vi.stubGlobal("speechSynthesis", synth);
  vi.stubGlobal("SpeechSynthesisUtterance", Utterance);
  return {
    queue,
    said: () => queue.map((utterance) => utterance.text),
    finish: () => {
      for (const utterance of queue.splice(0)) utterance.onend?.({} as never);
    },
    fail: () => queue[0]?.onerror?.({} as never),
  };
}

export const DEVICE_VOICE = { name: "Heera", lang: "en-IN", localService: true };
export const ONLINE_VOICE = { name: "Neerja Online", lang: "en-IN", localService: false };
