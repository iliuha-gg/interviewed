import { useQuery } from "@tanstack/react-query";
import { ApiError, request } from "./client";

export type Role = "owner" | "admin" | "user";
export type ControlAccess = { role: Role; permissions: string[] };
export const CONTROL_KEY = ["/control/me"];
/** Роль с сервера; перечитывается при возврате в приложение и после 403. */
export function useControl() {
  const q = useQuery({
    queryKey: CONTROL_KEY,
    queryFn: ({ signal }) => request<ControlAccess>("/control/me", signal),
    staleTime: 15000,
    refetchOnWindowFocus: true,
    retry: (n, e) => n < 2 && !(e instanceof ApiError && e.status < 500),
  });
  const access = q.data ?? { role: "user" as Role, permissions: [] };
  return {
    ...access,
    loaded: q.isSuccess,
    can: (p: string) =>
      access.role === "owner" || access.permissions.includes(p),
  };
}
