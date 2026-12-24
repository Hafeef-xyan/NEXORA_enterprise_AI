import { storedChoice } from "@/lib/stored-choice";

/** Whether answers offer a Read aloud button. Off until the person
 * turns it on: offices are shared. */
export type ReadAloudMode = "on" | "off";

export const READ_ALOUD_STORAGE_KEY = "nexora.read-aloud";

const choice = storedChoice<ReadAloudMode>(READ_ALOUD_STORAGE_KEY, ["on", "off"], "off");

export const setReadAloudMode = choice.set;
export const useReadAloudMode = choice.use;
