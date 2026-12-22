import { useEffect, useState } from "react";
import { ArrowLeft, Film, Video, ChevronDown } from "lucide-react";
import {
  api,
  headline,
  message,
  ApiError,
  type HistoryPage,
  type Summary,
  type Task,
} from "./remote";

const names = { film: "电影点播", join: "加入会议", create: "发起会议" };

function Detail({ id }: { id: string }) {
  const [result, setResult] = useState("正在读取…");
  useEffect(() => {
    let current = true;
    api<Task>("tasks/" + id + "?history=true")
      .then((t) => {
        if (current) setResult(t.detail || headline(t));
      })
      .catch((e) => {
        if (current)
          setResult(
            e instanceof ApiError && e.status === 404
              ? "记录已过期，请返回列表。"
              : message(e),
          );
      });
    return () => {
      current = false;
    };
  }, [id]);
  return <p role="status">{result}</p>;
}
export function Records({ back }: { back: () => void }) {
  const [open, expand] = useState(""),
    [items, list] = useState<Summary[]>([]),
    [before, cursor] = useState(""),
    [next, more] = useState<string | null>(null),
    [loading, load] = useState(true),
    [error, fail] = useState(""),
    [retry, refresh] = useState(0);
  useEffect(() => {
    let current = true;
    api<HistoryPage>("tasks" + (before ? "?before=" + before : ""))
      .then((page) => {
        if (!current) return;
        list((old) => (before ? [...old, ...page.items] : page.items));
        more(page.next);
      })
      .catch((e) => {
        if (current) fail(message(e));
      })
      .finally(() => {
        if (current) load(false);
      });
    return () => {
      current = false;
    };
  }, [before, retry]);
  return (
    <article className="control records">
      <button className="back" onClick={back}>
        <ArrowLeft size={18} />
        返回遥控器
      </button>
      <h1 tabIndex={-1}>最近七天</h1>
      <p>仅显示本次配对的任务。查看记录不会再次执行。</p>
      {items.map((t) => (
        <div className="entry" key={t.id}>
          <button
            aria-expanded={open === t.id}
            onClick={() => expand(open === t.id ? "" : t.id)}
          >
            {t.action === "film" ? <Film /> : <Video />}
            <span>
              {t.title || names[t.action]}
              <small>
                {headline(t)} ·{" "}
                {new Date(t.updated * 1000).toLocaleString("zh-CN", {
                  month: "numeric",
                  day: "numeric",
                  hour: "2-digit",
                  minute: "2-digit",
                  hour12: false,
                })}
              </small>
            </span>
            <ChevronDown size={18} />
          </button>
          {open === t.id && <Detail id={t.id} />}
        </div>
      ))}
      {loading ? (
        <p role="status">正在加载记录…</p>
      ) : error ? (
        <>
          <p role="alert">{error}</p>
          <button
            onClick={() => {
              load(true);
              fail("");
              cursor("");
              refresh((v) => v + 1);
            }}
          >
            重新加载
          </button>
        </>
      ) : next ? (
        <button
          className="secondary"
          onClick={() => {
            load(true);
            cursor(next);
          }}
        >
          加载更早记录
        </button>
      ) : !items.length ? (
        <div className="empty">最近七天还没有任务</div>
      ) : null}
    </article>
  );
}
