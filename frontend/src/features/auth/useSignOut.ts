import { useCallback } from "react";

import { toApiError } from "@/lib/api/errors";
import { useToast } from "@/ui";

import { session } from "./session";

/** Sign out this device. On success the router sends the person to
 * the sign-in page; on failure they stay, with a toast saying why. */
export function useSignOut(): () => Promise<void> {
  const toast = useToast();
  return useCallback(async () => {
    try {
      await session.signOut();
    } catch (error) {
      toast({
        tone: "trouble",
        title: "Couldn’t sign you out",
        description: toApiError(error).message,
      });
    }
  }, [toast]);
}
