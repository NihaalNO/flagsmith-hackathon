"use client";

import { useCallback, useState } from "react";
import { toast } from "sonner";

/**
 * Runs a user action (a POST, a sync, a delete): marks it busy while it runs, toasts the
 * error if it fails, and toasts `success` when it's given. `busy` is the id of the action
 * running, so a list can disable just that row. Resolves to the result, or undefined on error.
 */
export function useAction() {
  const [busy, setBusy] = useState<string | null>(null);

  const run = useCallback(async <T,>(id: string, action: () => Promise<T>,
                                     success?: string | ((result: T) => string | undefined)): Promise<T | undefined> => {
    setBusy(id);
    try {
      const result = await action();
      const message = typeof success === "function" ? success(result) : success;
      if (message) toast.success(message);
      return result;
    } catch (e) {
      toast.error((e as Error).message);
      return undefined;
    } finally {
      setBusy(null);
    }
  }, []);

  return { busy, run };
}
