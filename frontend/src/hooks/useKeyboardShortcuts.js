import { useEffect, useState } from "react";

function isTypingTarget(target) {
  const tag = String(target?.tagName || "").toLowerCase();
  return tag === "input" || tag === "textarea" || tag === "select" || target?.isContentEditable;
}

export function useKeyboardShortcuts({ enabled, setPage, onReviewAction, onNextLead, onPreviousLead }) {
  const [showHelp, setShowHelp] = useState(false);

  useEffect(() => {
    if (!enabled) return undefined;
    let chord = "";
    let timer = null;
    const clearChord = () => {
      chord = "";
      if (timer) window.clearTimeout(timer);
      timer = null;
    };
    const handler = (event) => {
      if (isTypingTarget(event.target)) return;
      const key = event.key.toLowerCase();
      if (key === "?") {
        event.preventDefault();
        setShowHelp(true);
        return;
      }
      if (key === "g") {
        chord = "g";
        timer = window.setTimeout(clearChord, 900);
        return;
      }
      if (chord === "g") {
        const targetPage = { d: "Dashboard", f: "Find Leads", r: "Review Leads", p: "Pipeline" }[key];
        if (targetPage) {
          event.preventDefault();
          setPage(targetPage);
        }
        clearChord();
        return;
      }
      if (key === "a") onReviewAction?.("approve");
      if (key === "r") onReviewAction?.("reject");
      if (key === "s") onReviewAction?.("save_for_later");
      if (key === "j") onNextLead?.();
      if (key === "k") onPreviousLead?.();
    };
    window.addEventListener("keydown", handler);
    return () => {
      clearChord();
      window.removeEventListener("keydown", handler);
    };
  }, [enabled, onNextLead, onPreviousLead, onReviewAction, setPage]);

  return { showHelp, setShowHelp };
}
