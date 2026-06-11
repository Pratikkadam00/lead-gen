import { useEffect, useState } from "react";

export function useAsync(loader, deps = []) {
  const [state, setState] = useState({ loading: true, data: null, error: "" });
  useEffect(() => {
    let alive = true;
    setState((current) => ({ ...current, loading: true, error: "" }));
    loader()
      .then((data) => alive && setState({ loading: false, data, error: "" }))
      .catch((error) => alive && setState({ loading: false, data: null, error: error.message || String(error) }));
    return () => {
      alive = false;
    };
  }, deps);
  return state;
}
