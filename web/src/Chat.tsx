import { useEffect, useRef, useState } from "react";
import {
  ChartNoAxesCombined,
  Download,
  History,
  MessageSquare,
  Plus,
  Search,
  Send,
  SquarePen,
} from "lucide-react";
import {
  date,
  download,
  request,
  useData,
  type Session,
  type Turn,
} from "./api";
import { Answer } from "./Results";
import { Heading, Notice } from "./ui";

const examples = [
  ["经营概览", "2018年第二季度的商品销售额和总订单量是多少？"],
  ["区域表现", "2018年4月销售额最高的5个客户州是哪些？"],
  ["趋势分析", "2018年4月至6月每月订单量及占比是多少？请给出分母。"],
  ["履约分析", "2018年5月和6月的平均履约时长分别是多少？"],
];
export type Draft = { question: string; nonce: number };
export function Chat({
  theme,
  draft,
  done,
  open,
}: {
  theme: string;
  draft: Draft;
  done: () => void;
  open: (id: string, trace: boolean) => void;
}) {
  const [sid, setSid] = useState(
    () => sessionStorage.getItem("chatbi.sid") || "",
  );
  const [question, input] = useState(""),
    [search, find] = useState(""),
    [history, showHistory] = useState(false);
  const [busy, setBusy] = useState(false),
    [progress, notify] = useState(""),
    [error, fail] = useState(""),
    [revision, bump] = useState(0);
  const lock = useRef(false),
    composer = useRef<HTMLTextAreaElement>(null),
    bottom = useRef<HTMLDivElement>(null);
  const sessions = useData<Session[]>(
    "sessions?search=" + encodeURIComponent(search),
    revision,
  );
  const turns = useData<Turn[]>(
    sid ? "sessions/" + sid + "/turns" : null,
    revision,
  );
  const appliedDraft = useRef(0);
  useEffect(() => {
    if (!busy && draft.nonce !== appliedDraft.current) {
      appliedDraft.current = draft.nonce;
      setSid("");
      sessionStorage.removeItem("chatbi.sid");
      input(draft.question);
      fail("");
      showHistory(false);
      composer.current?.focus();
    }
  }, [draft, busy]);
  const select = (id: string) => {
    setSid(id);
    if (id) sessionStorage.setItem("chatbi.sid", id);
    else sessionStorage.removeItem("chatbi.sid");
    fail("");
    input("");
    showHistory(false);
  };
  const send = async () => {
    const q = question.trim();
    if (!q || lock.current) return;
    lock.current = true;
    setBusy(true);
    notify("正在提交问题…");
    fail("");
    let accepted = false;
    try {
      const id =
        sid ||
        ((await (await request("sessions", { method: "POST" })).json())
          .id as string);
      setSid(id);
      sessionStorage.setItem("chatbi.sid", id);
      const res = await request("sessions/" + id + "/turns", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: q }),
      });
      const reader = res.body?.getReader();
      if (!reader) throw new Error("无法读取响应流，请检查会话记录。");
      const decode = new TextDecoder();
      let buffer = "",
        saved = false;
      while (true) {
        const chunk = await reader.read();
        buffer += decode.decode(chunk.value, { stream: !chunk.done });
        const lines = buffer.split("\n");
        buffer = lines.pop() || "";
        for (const line of lines.filter(Boolean)) {
          const msg = JSON.parse(line);
          if (msg.type === "accepted") {
            accepted = true;
            input("");
            bump((n) => n + 1);
            notify("问题已受理，正在执行分析…");
          }
          if (msg.type === "running")
            notify("Agent 正在运行，结果将在保存后显示…");
          if (msg.type === "saved") saved = true;
          if (msg.type === "error") throw new Error(msg.message);
        }
        if (chunk.done) break;
      }
      if (!saved)
        throw new Error("连接中断。请先刷新会话查看已受理问题的结果。");
      done();
      setTimeout(
        () => bottom.current?.scrollIntoView({ block: "nearest" }),
        180,
      );
    } catch (e) {
      fail(e instanceof Error ? e.message : "提交失败，请稍后重试。");
      if (!accepted) input(q);
    } finally {
      lock.current = false;
      setBusy(false);
      notify("");
      bump((n) => n + 1);
    }
  };
  return (
    <>
      <Heading
        title="智能问数"
        detail="用自然语言查询经营数据，在同一会话内继续追问。"
      >
        <div className="inline">
          <button
            className="btn"
            onClick={() => showHistory(!history)}
            disabled={busy}
          >
            <History size={16} />
            历史会话
          </button>
          <button
            className="btn primary"
            onClick={() => {
              select("");
              composer.current?.focus();
            }}
            disabled={busy}
          >
            <Plus size={16} />
            新建分析
          </button>
        </div>
      </Heading>
      {history && (
        <section className="panel session-picker">
          <label className="search">
            <Search />
            <input
              placeholder="搜索历史会话"
              value={search}
              onChange={(e) => find(e.target.value)}
            />
          </label>
          {!sessions.data ? (
            <Notice error={sessions.error} retry={sessions.reload} />
          ) : sessions.data.length ? (
            sessions.data.map((s) => (
              <button key={s.id} onClick={() => select(s.id)}>
                <MessageSquare size={16} />
                <b>{s.title}</b>
                <small>{date(s.updated)}</small>
              </button>
            ))
          ) : (
            <Notice text="没有匹配的会话。" />
          )}
        </section>
      )}
      {sid && !turns.data ? (
        <Notice error={turns.error} retry={turns.reload} />
      ) : !turns.data?.length ? (
        <section className="panel welcome">
          <span className="welcome-icon">
            <ChartNoAxesCombined size={32} />
          </span>
          <h2>想了解哪项经营表现？</h2>
          <p>从交易、区域或履约切入，也可以输入自己的问题。</p>
          <div className="suggestions">
            {examples.map(([t, q]) => (
              <button
                disabled={busy}
                key={t}
                onClick={() => {
                  input(q);
                  composer.current?.focus();
                }}
              >
                <b>{t}</b>
                <span>{q}</span>
              </button>
            ))}
          </div>
        </section>
      ) : (
        <div className="thread">
          {turns.data.map((t) => (
            <article className="panel article" key={t.id}>
              <div className="article-kicker">
                <SquarePen size={16} />
                {date(t.created)}
              </div>
              <h2>{t.question}</h2>
              {t.result ? (
                <>
                  <Answer r={t.result} theme={theme} />
                  <div className="inline">
                    <button
                      className="textbtn"
                      onClick={() => open(t.id, false)}
                    >
                      查看报告
                    </button>
                    <button
                      className="textbtn"
                      onClick={() => open(t.id, true)}
                    >
                      执行追溯
                    </button>
                  </div>
                </>
              ) : (
                <Notice
                  text={busy ? "正在处理本轮问题…" : "此轮尚无已保存结果。"}
                />
              )}
            </article>
          ))}
          <div ref={bottom} />
          <div className="inline">
            <button className="textbtn" onClick={turns.reload}>
              刷新会话
            </button>
            <button
              className="textbtn"
              onClick={() =>
                download(
                  "会话-" + sid + ".json",
                  JSON.stringify(turns.data, null, 2),
                  "application/json",
                )
              }
            >
              <Download size={14} />
              导出会话
            </button>
          </div>
        </div>
      )}
      <div className="composer panel">
        {error && <Notice error={error} />}
        <label htmlFor="ask">{sid ? "继续追问" : "提出问题"}</label>
        <textarea
          ref={composer}
          id="ask"
          placeholder="例如：2018 年第二季度各月的商品销售额是多少？"
          maxLength={4000}
          value={question}
          disabled={busy}
          onChange={(e) => input(e.target.value)}
          onKeyDown={(e) => {
            if (
              (e.ctrlKey || e.metaKey) &&
              e.key === "Enter" &&
              !e.nativeEvent.isComposing
            ) {
              e.preventDefault();
              void send();
            }
          }}
        />
        <div className="between">
          <small aria-live="polite">
            {progress || "问题、近期对话及有限聚合证据将发送至 DeepSeek。"}
          </small>
          <button
            className="btn primary"
            disabled={busy || !question.trim()}
            onClick={send}
          >
            <Send size={16} />
            提交问题
          </button>
        </div>
      </div>
    </>
  );
}
