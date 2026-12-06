"use client";

import { useEffect, useRef } from "react";
import type { Direction } from "@/lib/types";

/** How long the flash color holds before the CSS transition fades it out. */
export const FLASH_HOLD_MS = 120;

/**
 * Briefly adds `flash-up` / `flash-down` to the element whenever a new tick
 * (new timestamp) arrives with a non-flat direction. Removing the class lets
 * the `.flashable` background transition fade it over ~500ms. Imperative
 * classList keeps 500ms ticks from re-rendering the row twice.
 */
export function usePriceFlash<T extends HTMLElement>(
  timestamp: number | undefined,
  direction: Direction | undefined,
) {
  const ref = useRef<T>(null);
  const lastTimestamp = useRef<number | undefined>(undefined);

  useEffect(() => {
    const el = ref.current;
    if (!el || timestamp === undefined) return;
    const isFirst = lastTimestamp.current === undefined;
    const isNew = timestamp !== lastTimestamp.current;
    lastTimestamp.current = timestamp;
    // The first price seen is not a "change" — don't flash on mount.
    if (isFirst || !isNew || !direction || direction === "flat") return;

    const cls = direction === "up" ? "flash-up" : "flash-down";
    el.classList.remove("flash-up", "flash-down");
    el.classList.add(cls);
    const timer = setTimeout(() => el.classList.remove(cls), FLASH_HOLD_MS);
    return () => {
      clearTimeout(timer);
      el.classList.remove(cls);
    };
  }, [timestamp, direction]);

  return ref;
}
