import { useCallback, useState } from "react";

let toastSequence = 0;

export function useToast() {
  const [toasts, setToasts] = useState([]);

  const removeToast = useCallback((id) => {
    setToasts((items) => items.filter((item) => item.id !== id));
  }, []);

  const pushToast = useCallback((message, tone = "info") => {
    const id = `${Date.now()}-${toastSequence += 1}`;
    setToasts((items) => [...items.slice(-2), { id, message, tone }]);
    window.setTimeout(() => removeToast(id), 4000);
    return id;
  }, [removeToast]);

  return { toasts, pushToast, removeToast };
}
