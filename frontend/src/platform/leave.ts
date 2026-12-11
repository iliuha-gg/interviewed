/** Защита несохранённого черновика: вкладки и «Назад» спрашивают перед уходом. */
let dirty: string | null = null;
export function setDirty(message: string | null) {
  dirty = message;
}
export function mayLeave() {
  if (!dirty) return true;
  const ok = window.confirm(dirty);
  if (ok) dirty = null;
  return ok;
}
if (typeof window !== "undefined")
  window.addEventListener("beforeunload", (e) => {
    if (dirty) e.preventDefault();
  });
