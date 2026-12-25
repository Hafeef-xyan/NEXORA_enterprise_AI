import { remember, remembered } from "@/lib/remembered";

/** Whether this person has been shown around in this browser. */
export const tourKey = (userId: string) => `nexora.tour.${userId}`;
export const hasToured = (userId: string) => remembered(tourKey(userId)) !== null;
export const markToured = (userId: string) => remember(tourKey(userId), "done");
