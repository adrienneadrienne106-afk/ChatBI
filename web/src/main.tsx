import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  Activity,
  BookOpen,
  ChevronRight,
  Database,
  FileBarChart2,
  Gauge,
  LayoutDashboard,
  Menu,
  MessageSquareText,
  Moon,
  Sun,
  Workflow,
  X,
} from "lucide-react";
import { Dashboard } from "./Dashboard";
import { Chat, type Draft } from "./Chat";
import { Archive } from "./Results";
import { EvaluationPage, Knowledge } from "./Explore";
import { useData, type Status } from "./api";
import "./styles.css";

const pages = [
  {
    id: "dashboard",
    label: "经营看板",
    icon: LayoutDashboard,
    group: "分析工作台",
  },
  {
    id: "chat",
    label: "智能问数",
    icon: MessageSquareText,
    group: "分析工作台",
  },
  {
    id: "reports",
    label: "分析报告",
    icon: FileBarChart2,
    group: "分析工作台",
  },
  { id: "metrics", label: "指标知识库", icon: BookOpen, group: "数据与治理" },
  { id: "evaluation", label: "效果评测", icon: Gauge, group: "数据与治理" },
  { id: "trace", label: "执行追溯", icon: Workflow, group: "数据与治理" },
];
const route = () =>
  pages.find((p) => p.id === location.hash.slice(1).split("/")[0]) || pages[0];
function App() {
  const [page, setPage] = useState(route),
    [tid, record] = useState(() => location.hash.split("/")[1] || "");
  const [menu, show] = useState(false),
    [theme, setTheme] = useState(
      () =>
        localStorage.getItem("chatbi.theme") ||
        (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light"),
    );
  const [draft, setDraft] = useState<Draft>({ nonce: 0, question: "" }),
    [revision, bump] = useState(0);
  const [chatVisited, visitChat] = useState(route().id === "chat");
  const status = useData<Status>("status");
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem("chatbi.theme", theme);
  }, [theme]);
  useEffect(() => {
    const update = () => {
      const p = route();
      setPage(p);
      if (p.id === "chat") visitChat(true);
      record(location.hash.split("/")[1] || "");
      show(false);
      window.scrollTo(0, 0);
    };
    const escape = (e: KeyboardEvent) => {
      if (e.key === "Escape") show(false);
    };
    window.addEventListener("hashchange", update);
    window.addEventListener("keydown", escape);
    return () => {
      window.removeEventListener("hashchange", update);
      window.removeEventListener("keydown", escape);
    };
  }, []);
  return (
    <div className="shell">
      {menu && (
        <button
          className="scrim"
          aria-label="关闭导航"
          onClick={() => show(false)}
        />
      )}
      <aside className={menu ? "open" : ""}>
        <a className="brand" href="#dashboard">
          <span className="brandmark">
            <i />
            <i />
            <i />
          </span>
          Chat<span>BI</span>
        </a>
        <button
          className="close-nav"
          aria-label="关闭导航"
          onClick={() => show(false)}
        >
          <X />
        </button>
        <div className="workspace">
          <div className="workspace-icon">
            <Database size={19} />
          </div>
          <div>
            <b>Olist 分析空间</b>
            <small>电商经营分析</small>
          </div>
        </div>
        <nav>
          {["分析工作台", "数据与治理"].map((group) => (
            <div key={group}>
              <h2>{group}</h2>
              {pages
                .filter((p) => p.group === group)
                .map((p) => (
                  <a
                    href={"#" + p.id}
                    onClick={() => show(false)}
                    key={p.id}
                    aria-current={page.id === p.id ? "page" : undefined}
                  >
                    <p.icon size={18} />
                    {p.label}
                  </a>
                ))}
            </div>
          ))}
        </nav>
        <div className="side-foot">
          <span className="side-symbol">
            <Activity size={17} />
          </span>
          <div>
            <b>ChatBI 分析引擎</b>
            <small>{status.data?.version || "版本读取中"}</small>
          </div>
        </div>
      </aside>
      <main>
        <div className="topbar">
          <div className="inline">
            <button
              className="mobile-menu iconbtn"
              aria-label="打开导航"
              onClick={() => show(true)}
            >
              <Menu />
            </button>
            <span className="crumb">工作空间</span>
            <ChevronRight size={14} />
            <strong>{page.label}</strong>
          </div>
          <div className="inline">
            <span className={"connection " + (status.data ? "online" : "")}>
              <i />
              {status.data
                ? "API 已连接"
                : status.error
                  ? "API 离线"
                  : "正在连接"}
            </span>
            <span className="divider" />
            <button
              className="iconbtn"
              title="切换主题"
              aria-label={theme === "light" ? "切换深色主题" : "切换浅色主题"}
              onClick={() => setTheme(theme === "light" ? "dark" : "light")}
            >
              {theme === "light" ? <Moon size={18} /> : <Sun size={18} />}
            </button>
          </div>
        </div>
        <div className="content">
          {page.id === "dashboard" && (
            <Dashboard theme={theme} status={status.data} />
          )}
          {chatVisited && (
            <div hidden={page.id !== "chat"}>
              <Chat
                theme={theme}
                draft={draft}
                done={() => bump((n) => n + 1)}
                open={(id, trace) =>
                  (location.hash = (trace ? "trace" : "reports") + "/" + id)
                }
              />
            </div>
          )}
          {page.id === "metrics" && (
            <Knowledge
              ask={(q) => {
                setDraft({ question: q, nonce: Date.now() });
                location.hash = "chat";
              }}
            />
          )}
          {page.id === "evaluation" && <EvaluationPage theme={theme} />}
          {(page.id === "trace" || page.id === "reports") && (
            <Archive
              key={page.id + tid}
              theme={theme}
              trace={page.id === "trace"}
              initial={tid}
              revision={revision}
            />
          )}
        </div>
      </main>
    </div>
  );
}
createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
);
