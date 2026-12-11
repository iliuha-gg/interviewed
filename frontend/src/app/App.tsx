import * as motion from "motion/react-m";
import {
  lazy,
  Suspense,
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
} from "react";
import {
  Link,
  Route,
  Routes,
  useLocation,
  useNavigate,
  useNavigationType,
} from "react-router-dom";
import { MotionConfig } from "motion/react";
import { usePreferences } from "../platform/preferences";
import { mayLeave } from "../platform/leave";
import { takeStartRoute, useEnvironment } from "../platform/telegram";
import Boundary from "../components/Boundary";
import { useOnline } from "../platform/network";
import { Icon } from "../components/Icon";
import LiquidTabs, { tabIndex } from "../components/LiquidTabs";
import { Avatar, Empty } from "../components/ui";
import { BrandMark, Wordmark } from "../components/Brand";
import { useData } from "../api/client";
import type { Dashboard, Profile } from "../api/contracts";
const Home = lazy(() => import("../features/home/Home"));
const Learn = lazy(() => import("../features/learning/Learning"));
const Reader = lazy(() => import("../features/learning/Reader"));
const Quiz = lazy(() => import("../features/quiz/Quiz"));
const Stats = lazy(() => import("../features/statistics/Stats"));
const Profile = lazy(() => import("../features/profile/Profile"));
const Mistakes = lazy(() => import("../features/mistakes/Mistakes"));
// Отдельный чанк: обычный пользователь его не загружает.
const Control = lazy(() => import("../features/control/Control"));
const positions = new Map<string, number>();
function Restore({ id, pop }: { id: string; pop: boolean }) {
  useLayoutEffect(() => {
    const y = pop ? (positions.get(id) ?? 0) : 0;
    const html = document.documentElement;
    html.style.scrollBehavior = "auto";
    window.scrollTo(0, y);
    let observer: ResizeObserver | undefined;
    if (y > 0 && scrollY < y) {
      observer = new ResizeObserver(() => {
        window.scrollTo(0, y);
        if (scrollY >= y) observer?.disconnect();
      });
      observer.observe(document.body);
    }
    const stop = () => observer?.disconnect();
    window.addEventListener("pointerdown", stop, { once: true });
    window.addEventListener("wheel", stop, { once: true });
    return () => {
      stop();
      window.removeEventListener("pointerdown", stop);
      window.removeEventListener("wheel", stop);
      positions.set(id, scrollY);
      if (positions.size > 60) positions.delete(positions.keys().next().value!);
    };
  }, [id, pop]);
  return null;
}
export default function App() {
  const p = usePreferences();
  const online = useOnline();
  const nav = useNavigate();
  const loc = useLocation();
  const type = useNavigationType();
  const path = loc.pathname;
  const back = useCallback(() => {
    if (!mayLeave()) return;
    if (window.history.state?.idx > 0) nav(-1);
    else nav(path.split("/").slice(0, -1).join("/") || "/", { replace: true });
  }, [nav, path]);
  useEffect(() => {
    // Ссылка запуска открывает экран поверх главной: «Назад» вернёт на неё.
    // Параметр убирается из адреса, чтобы перезагрузка не повторила переход.
    const target = takeStartRoute();
    if (!target || path !== "/") return;
    nav({ pathname: "/", hash: loc.hash }, { replace: true });
    nav(target);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  const deep = !["/", "/theory", "/tests", "/stats", "/control"].includes(path);
  useEnvironment(p, deep ? back : null);
  const home = useData<Dashboard>("/dashboard", path === "/");
  const user = useData<Profile>("/users/me", path !== "/");
  const profile = user.data ?? home.data?.profile;
  const focused =
    /^\/theory\/lesson\/|^\/tests\/(attempt|results|review)\//.test(path);
  const prev = useRef(path);
  const direction =
    type === "POP" ? -1 : tabIndex(path) < tabIndex(prev.current) ? -1 : 1;
  useLayoutEffect(() => {
    prev.current = path;
  }, [path]);
  return (
    <MotionConfig reducedMotion={p.motion ? "user" : "always"}>
      <a className="skip" href="#content">
        К содержанию
      </a>
      <header id="top">
        <div className="topinner">
          {deep ? (
            <button className="backbtn" onClick={back}>
              <Icon name="back" size={18} />
              Назад
            </button>
          ) : (
            <Link to="/" className="brand">
              <BrandMark size={28} />
              <Wordmark />
            </Link>
          )}
          <span className="brandcourse">Python Backend</span>
          <Link className="profile-link" aria-label="Профиль" to="/profile">
            {profile ? <Avatar p={profile} /> : <Icon name="person" />}
          </Link>
        </div>
      </header>
      <main id="content" tabIndex={-1} className={focused ? "focus-main" : ""}>
        {!online && (
          <p className="offline" role="status">
            Нет подключения к интернету
          </p>
        )}
        {path === "/" &&
          typeof (loc.state as { notice?: unknown } | null)?.notice ===
            "string" && (
            <p className="offline" role="status">
              {(loc.state as { notice: string }).notice}
            </p>
          )}
        <Boundary key={path}>
          <Suspense
            fallback={
              <div
                className="skeleton"
                role="status"
                aria-label="Загрузка экрана"
              >
                <i />
                <i />
              </div>
            }
          >
            <Restore id={loc.key} pop={type === "POP"} />
            <motion.div
              key={path}
              initial={{ opacity: 0.64, x: direction * 7 }}
              animate={{ opacity: 1, x: 0 }}
              transition={{ duration: 0.17 }}
            >
              <Routes>
                <Route path="/" element={<Home />} />
                <Route path="/theory" element={<Learn />} />
                <Route path="/theory/subject/:subject" element={<Learn />} />
                <Route path="/theory/chapter/:chapter" element={<Learn />} />
                <Route path="/theory/lesson/:id" element={<Reader />} />
                <Route path="/tests/*" element={<Quiz />} />
                <Route path="/stats" element={<Stats />} />
                <Route path="/mistakes" element={<Mistakes />} />
                <Route path="/profile" element={<Profile />} />
                <Route path="/control/*" element={<Control />} />
                <Route
                  path="*"
                  element={
                    <Empty>
                      Такой страницы нет — но до интервью всё ещё один шаг.{" "}
                      <Link to="/">На главную</Link>
                    </Empty>
                  }
                />
              </Routes>
            </motion.div>
          </Suspense>
        </Boundary>
      </main>
      {!focused && <LiquidTabs />}
    </MotionConfig>
  );
}
