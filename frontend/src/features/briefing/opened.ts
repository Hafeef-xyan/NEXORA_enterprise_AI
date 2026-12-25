import { remember, remembered } from "@/lib/remembered";

/** Whether this person opened today's briefing in this browser. */
const key = (userId: string) => `nexora.briefing.${userId}`;
const today = () => new Date().toDateString();

export const openedToday = (userId: string) => remembered(key(userId)) === today();
export const markOpened = (userId: string) => remember(key(userId), today());
