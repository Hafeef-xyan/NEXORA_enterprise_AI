import { useSyncExternalStore } from "react";

/**
 * Reading aloud with the browser's own speech.
 *
 * Only voices that run on this device are used. The others ("online"
 * voices) send the text to the browser's maker, and answers hold
 * company data. With no such voice, nothing is read.
 */

/** Indian English first (the company is Indian), then any English. */
const LANGUAGES = ["en-in", "en-gb", "en"];

/** Dottie is a she: of several voices, one that suits her. */
const SUITS_HER = /heera|zira|hazel|susan|veena|samantha|karen|moira|female/i;

const synth = (): SpeechSynthesis | null =>
  "speechSynthesis" in window ? window.speechSynthesis : null;

export function deviceVoice(): SpeechSynthesisVoice | null {
  const voices = (synth()?.getVoices() ?? []).filter((voice) => voice.localService);
  // Android writes en_IN.
  const language = (voice: SpeechSynthesisVoice) => voice.lang.toLowerCase().replace("_", "-");
  for (const wanted of LANGUAGES) {
    const matches = voices.filter((voice) => language(voice).startsWith(wanted));
    const match = matches.find((voice) => SUITS_HER.test(voice.name)) ?? matches[0];
    if (match) return match;
  }
  return null;
}

const listeners = new Set<() => void>();
/** What is being read: an answer's id. One thing at a time. */
let speaking: string | null = null;

function setSpeaking(id: string | null) {
  if (speaking === id) return;
  speaking = id;
  for (const listener of listeners) listener();
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => void listeners.delete(listener);
}

/** What is being read now, or null. */
export const useSpeaking = () => useSyncExternalStore(subscribe, () => speaking);

function subscribeVoices(listener: () => void) {
  // Browsers load their voices after the page.
  const speech = synth();
  speech?.addEventListener("voiceschanged", listener);
  return () => speech?.removeEventListener("voiceschanged", listener);
}

/** Whether this browser has a voice that stays on the device. */
export const useCanSpeak = () =>
  useSyncExternalStore(subscribeVoices, () => deviceVoice() !== null);

/** Stop reading: everything, or only this answer. */
export function stopSpeaking(id?: string) {
  if (speaking === null || (id !== undefined && speaking !== id)) return;
  setSpeaking(null);
  synth()?.cancel();
}

/** Read the pieces in order, in place of anything being read. */
export function speak(id: string, pieces: readonly string[], onError?: () => void) {
  stopSpeaking();
  const speech = synth();
  const voice = deviceVoice();
  if (!speech || !voice) {
    onError?.();
    return;
  }
  if (pieces.length === 0) return;

  // Something may be left from before a reload.
  speech.cancel();
  setSpeaking(id);
  const utterances = pieces.map((piece) => {
    const utterance = new SpeechSynthesisUtterance(piece);
    utterance.voice = voice;
    utterance.lang = voice.lang;
    return utterance;
  });
  const current = () => speaking === id && active === utterances;
  // Also keeps them from being collected: Chrome then drops "end".
  active = utterances;
  utterances.at(-1)!.onend = () => {
    if (current()) setSpeaking(null);
  };
  for (const utterance of utterances) {
    utterance.onerror = () => {
      // Stopping is an "error" too, but by then it isn't current.
      if (!current()) return;
      stopSpeaking(id);
      onError?.();
    };
    speech.speak(utterance);
  }
}
let active: readonly SpeechSynthesisUtterance[] = [];

// Speech outlives the page that started it.
if (typeof window !== "undefined") window.addEventListener("pagehide", () => stopSpeaking());
