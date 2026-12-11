import { useState } from "react";
import { cache, request, write } from "../api/client";
import { inviteNote, restrict, restart, type AuthStatus } from "../api/session";
import { BrandMark } from "../components/Brand";
import type { Restriction } from "../api/client";

const TITLES: Record<string, string> = {
  maintenance: "Небольшой перерыв",
  blocked: "Доступ заблокирован",
  denied: "Доступ закрыт",
  expired: "Срок доступа истёк",
  invite_required: "Вход по приглашению",
  request: "Доступ по заявке",
  pending: "Заявка на рассмотрении",
  registration_closed: "Регистрация закрыта",
};

/** Экраны ограниченного доступа; прогресс пользователя при этом сохраняется. */
export default function Access({ r }: { r: Restriction; status?: AuthStatus }) {
  const [note, setNote] = useState("");
  const [code, setCode] = useState("");
  const [message, setMessage] = useState<string | null>(inviteNote);
  const [busy, setBusy] = useState(false);
  async function check() {
    if (r.access === "registration_closed") return restart();
    setBusy(true);
    try {
      const me = await request<{ allowed: boolean } & Partial<Restriction>>(
        "/access/me",
      );
      if (me.allowed) {
        cache.clear();
        restrict(null);
      } else restrict({ access: me.access!, message: me.message! });
    } catch {
      setMessage("Не удалось проверить. Попробуйте ещё раз.");
    } finally {
      setBusy(false);
    }
  }
  async function run(f: () => Promise<{ message: string }>) {
    setBusy(true);
    try {
      setMessage((await f()).message);
      await check();
    } catch (e) {
      setMessage(
        e instanceof Error && "detail" in e && typeof e.detail === "string"
          ? e.detail
          : "Не получилось. Проверьте данные и попробуйте снова.",
      );
    } finally {
      setBusy(false);
    }
  }
  const canInvite = [
    "invite_required",
    "expired",
    "request",
    "pending",
  ].includes(r.access);
  return (
    <main className="auth-gate narrow">
      <section className="panel inset access" role="alert">
        <BrandMark size={40} />
        <h1>{TITLES[r.access] ?? "Доступ ограничен"}</h1>
        <p>{r.message}</p>
        {message && (
          <p className="access-note" role="status">
            {message}
          </p>
        )}
        {r.access === "request" && (
          <>
            <label className="field">
              <span>Пара слов о себе (необязательно)</span>
              <textarea
                maxLength={500}
                value={note}
                onChange={(e) => setNote(e.target.value)}
              />
            </label>
            <button
              className="primary"
              disabled={busy}
              onClick={() =>
                run(() =>
                  write<{ message: string }>("/access/request", "POST", {
                    note: note.trim() || null,
                  }),
                )
              }
            >
              Отправить заявку
            </button>
          </>
        )}
        {canInvite && (
          <div className="access-code">
            <label className="field">
              <span>Код приглашения</span>
              <input
                autoComplete="off"
                value={code}
                onChange={(e) => setCode(e.target.value.trim())}
              />
            </label>
            <button
              className="outline"
              disabled={busy || code.length < 16}
              onClick={() =>
                run(() =>
                  write<{ message: string }>("/access/redeem", "POST", {
                    code,
                  }),
                )
              }
            >
              Применить приглашение
            </button>
          </div>
        )}
        <button className="outline" disabled={busy} onClick={check}>
          Проверить снова
        </button>
      </section>
    </main>
  );
}
