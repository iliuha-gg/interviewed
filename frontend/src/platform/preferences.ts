import { useSyncExternalStore } from "react";
export type Pref = {
  theme: "auto" | "light" | "dark";
  motion: boolean;
  haptics: boolean;
};
const defaults: Pref = { theme: "auto", motion: true, haptics: true };
function stored(): Pref {
  try {
    const x = JSON.parse(localStorage.getItem("interview-appearance") || "{}");
    return {
      theme: ["light", "dark"].includes(x.theme) ? x.theme : "auto",
      motion: x.motion !== false,
      haptics: x.haptics !== false,
    };
  } catch {
    return defaults;
  }
}
let pref = stored();
const listeners = new Set<() => void>();
export function configure(change: Partial<Pref>) {
  pref = { ...pref, ...change };
  try {
    localStorage.setItem("interview-appearance", JSON.stringify(pref));
  } catch {
    /* Настройки остаются в памяти. */
  }
  listeners.forEach((f) => f());
}
export const usePreferences = () =>
  useSyncExternalStore(
    (fn) => {
      listeners.add(fn);
      return () => {
        listeners.delete(fn);
      };
    },
    () => pref,
  );
export const hapticsEnabled = () => pref.haptics;
