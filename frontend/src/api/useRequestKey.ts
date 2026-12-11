import { useRef } from "react";
export function useRequestKey() {
  const previous = useRef({ config: "", key: "" });
  return (config: unknown) => {
    const s = JSON.stringify(config);
    if (previous.current.config !== s || !previous.current.key)
      previous.current = { config: s, key: crypto.randomUUID() };
    return previous.current.key;
  };
}
