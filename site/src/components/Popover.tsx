// What every pop-up shares: it closes on a click anywhere else, on Escape, or when another one opens (that
// click is "anywhere else" too), and it stays inside the window.
import { useEffect, useState, type RefObject } from "react";

/** Closes when the reader clicks outside `ref` or presses Escape. */
export function useDismiss(open: boolean, ref: RefObject<HTMLElement | null>, close: (escaped: boolean) => void) {
  useEffect(() => {
    if (!open) return;
    const onPointer = (e: PointerEvent) => {
      if (!ref.current?.contains(e.target as Node)) close(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") close(true);
    };
    document.addEventListener("pointerdown", onPointer, true);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("pointerdown", onPointer, true);
      document.removeEventListener("keydown", onKey);
    };
  });
}

/** How far to move an open pop-up sideways so it doesn't run off the screen. */
export function useFit(open: boolean, ref: RefObject<HTMLElement | null>): number {
  const [shift, setShift] = useState(0);
  useEffect(() => {
    const el = ref.current;
    if (!open || !el) {
      setShift(0);
      return;
    }
    const r = el.getBoundingClientRect();
    const width = document.documentElement.clientWidth;
    if (r.right > width - 8) setShift(Math.max(width - 8 - r.right, 8 - r.left));
    else if (r.left < 8) setShift(8 - r.left);
  }, [open, ref]);
  return shift;
}
