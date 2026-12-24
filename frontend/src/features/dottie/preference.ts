import { storedChoice } from "@/lib/stored-choice";

/** How much of Dottie to show: all of her, only her face beside the
 * question box (and still), or nothing. */
export type DottieMode = "full" | "quiet" | "off";

export const DOTTIE_STORAGE_KEY = "nexora.dottie";

const choice = storedChoice<DottieMode>(DOTTIE_STORAGE_KEY, ["full", "quiet", "off"], "full");

export const setDottieMode = choice.set;
export const useDottieMode = choice.use;
