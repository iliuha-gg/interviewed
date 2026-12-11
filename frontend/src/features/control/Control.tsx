import "./control.css";
import { lazy, Suspense, useEffect, type ComponentType } from "react";
import {
  Navigate,
  Route,
  Routes,
  useLocation,
  useNavigate,
} from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { CONTROL_KEY, useControl } from "../../api/control";
import { request } from "../../api/client";
import { Icon } from "../../components/Icon";
import { Group, Notice, Row, Skeleton } from "./kit";

type Module = {
  path: string;
  title: string;
  detail: string;
  icon: string;
  tone: string;
  section: "team" | "people" | "learning" | "platform";
  /** Достаточно любого из прав; пусто — только владелец. */
  any: string[];
  view: ComponentType;
};
const view = (f: () => Promise<{ default: ComponentType }>) => lazy(f);
/** Реестр разделов. Сервер проверяет права сам; здесь только видимость. */
export const MODULES: Module[] = [
  {
    path: "dashboard",
    title: "Обзор",
    detail: "Пользователи, активность, обучение",
    icon: "stats",
    tone: "blue",
    section: "people",
    any: ["analytics.overview"],
    view: view(() => import("./Dashboard")),
  },
  {
    path: "users",
    title: "Пользователи",
    detail: "Поиск, доступ, блокировка, заметки",
    icon: "users",
    tone: "indigo",
    section: "people",
    any: ["users.read"],
    view: view(() => import("./Users")),
  },
  {
    path: "access",
    title: "Доступ",
    detail: "Режим, заявки, обслуживание",
    icon: "lock",
    tone: "green",
    section: "people",
    any: [
      "users.access.grant",
      "users.access.revoke",
      "system.maintenance.manage",
    ],
    view: view(() => import("./AccessCenter")),
  },
  {
    path: "invitations",
    title: "Приглашения",
    detail: "Ссылки с лимитом и сроком",
    icon: "mail",
    tone: "teal",
    section: "people",
    any: ["invitations.read"],
    view: view(() => import("./Invitations")),
  },
  {
    path: "content",
    title: "Content Studio",
    detail: "Задания, уроки, публикация, импорт",
    icon: "pen",
    tone: "orange",
    section: "learning",
    any: ["content.read"],
    view: view(() => import("./Content")),
  },
  {
    path: "analytics",
    title: "Аналитика обучения",
    detail: "Трудные задания, завершение, конверсии",
    icon: "pulse",
    tone: "indigo",
    section: "learning",
    any: ["analytics.learning", "analytics.questions", "analytics.retention"],
    view: view(() => import("./Analytics")),
  },
  {
    path: "feedback",
    title: "Обратная связь",
    detail: "Сообщения об ошибках",
    icon: "chat",
    tone: "pink",
    section: "learning",
    any: ["feedback.read"],
    view: view(() => import("./Inbox")),
  },
  {
    path: "broadcasts",
    title: "Рассылки",
    detail: "Сообщения пользователям в Telegram",
    icon: "megaphone",
    tone: "red",
    section: "platform",
    any: ["broadcasts.read"],
    view: view(() => import("./Broadcasts")),
  },
  {
    path: "features",
    title: "Функции",
    detail: "Флаги и аудитории",
    icon: "toggle",
    tone: "blue",
    section: "platform",
    any: ["features.read"],
    view: view(() => import("./Features")),
  },
  {
    path: "system",
    title: "Состояние системы",
    detail: "База, процесс, очередь, ошибки",
    icon: "pulse",
    tone: "green",
    section: "platform",
    any: ["system.health.read"],
    view: view(() => import("./System")),
  },
  {
    path: "audit",
    title: "Журнал аудита",
    detail: "Кто, что и когда изменил",
    icon: "journal",
    tone: "graphite",
    section: "platform",
    any: ["audit.read"],
    view: view(() => import("./Audit")),
  },
  {
    path: "settings",
    title: "Настройки",
    detail: "Регистрация, обратная связь, приглашения",
    icon: "gear",
    tone: "graphite",
    section: "platform",
    any: [],
    view: view(() => import("./Settings")),
  },
  {
    path: "admins",
    title: "Администраторы",
    detail: "Назначение, права, приостановка",
    icon: "key",
    tone: "gold",
    section: "team",
    any: [],
    view: view(() => import("./Admins")),
  },
  {
    path: "presets",
    title: "Наборы прав",
    detail: "Встроенные и собственные",
    icon: "layers",
    tone: "graphite",
    section: "team",
    any: [],
    view: view(() => import("./Presets")),
  },
];
const SECTIONS = {
  team: "Команда",
  people: "Пользователи и доступ",
  learning: "Обучение",
  platform: "Платформа",
} as const;

export default function Control() {
  const c = useControl();
  const loc = useLocation();
  const nav = useNavigate();
  // Пока раздел открыт, роль сверяется раз в минуту: отзыв виден без перезапуска.
  useQuery({
    queryKey: CONTROL_KEY,
    queryFn: ({ signal }) => request("/control/me", signal),
    refetchInterval: 60000,
    enabled: c.loaded && c.role !== "user",
  });
  const owner = c.role === "owner";
  const visible = MODULES.filter((m) =>
    owner ? true : m.any.length > 0 && m.any.some(c.can),
  );
  useEffect(() => {
    if (c.loaded && c.role === "user")
      nav("/", {
        replace: true,
        state: {
          notice: "Раздел управления недоступен для вашей учётной записи.",
        },
      });
  }, [c.loaded, c.role, nav]);
  if (!c.loaded || c.role === "user")
    return (
      <div className="control">
        <Skeleton />
      </div>
    );
  return (
    <div className="control" data-owner={owner}>
      <Routes>
        <Route index element={<Home modules={visible} owner={owner} />} />
        {visible.map((m) => (
          <Route
            key={m.path}
            path={m.path + "/*"}
            element={
              <Suspense fallback={<Skeleton />}>
                <m.view />
              </Suspense>
            }
          />
        ))}
        <Route
          path="*"
          element={
            <Navigate
              to="/control"
              replace
              state={{
                notice:
                  loc.pathname.split("/").length > 2
                    ? "Раздел недоступен: права изменились или не выданы."
                    : undefined,
              }}
            />
          }
        />
      </Routes>
    </div>
  );
}

function Home({ modules, owner }: { modules: Module[]; owner: boolean }) {
  const notice = (useLocation().state as { notice?: string } | null)?.notice;
  return (
    <>
      {owner ? (
        <section className="c-hero c-head-owner">
          <span className="c-owner">
            <Icon name="crown" size={13} /> Владелец
          </span>
          <h1>Gode Mode</h1>
          <p>Your platform. Your rules.</p>
        </section>
      ) : (
        <header className="c-head">
          <div>
            <h1>Admin</h1>
            <p>Разделы, доступные по вашим правам</p>
          </div>
        </header>
      )}
      {notice && <Notice>{notice}</Notice>}
      {(Object.keys(SECTIONS) as (keyof typeof SECTIONS)[]).map((s) => {
        const list = modules.filter((m) => m.section === s);
        return (
          list.length > 0 && (
            <Group key={s} title={SECTIONS[s]}>
              {list.map((m) => (
                <Row
                  key={m.path}
                  icon={m.icon}
                  tone={m.tone}
                  title={m.title}
                  detail={m.detail}
                  to={"/control/" + m.path}
                />
              ))}
            </Group>
          )
        );
      })}
    </>
  );
}
