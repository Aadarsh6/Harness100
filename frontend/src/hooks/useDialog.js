import { useEffect, useRef } from "react";

const FOCUSABLE =
  'a[href],button:not([disabled]),textarea:not([disabled]),input:not([disabled]),select:not([disabled]),summary,[tabindex]:not([tabindex="-1"])';

/** Escape to close, Tab stays inside, page scroll locked, focus restored on close. */
export function useDialog(ref, onClose, initialFocus) {
  const closeRef = useRef(onClose);

useEffect(() => {
  closeRef.current = onClose;
}, [onClose]);

  useEffect(() => {
    const node = ref.current;
    if (!node) return;

    const previous = document.activeElement;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";

    const items = () => [...node.querySelectorAll(FOCUSABLE)];
    (initialFocus?.current ?? items()[0])?.focus();

    function onKeyDown(event) {
      if (event.key === "Escape") {
        event.stopPropagation();
        closeRef.current();
        return;
      }
      if (event.key !== "Tab") return;

      const list = items();
      if (!list.length) return;
      const first = list[0];
      const last = list[list.length - 1];

      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    }

    node.addEventListener("keydown", onKeyDown);
    return () => {
      node.removeEventListener("keydown", onKeyDown);
      document.body.style.overflow = previousOverflow;
      previous?.focus?.();
    };
  }, [ref, initialFocus]);
}
