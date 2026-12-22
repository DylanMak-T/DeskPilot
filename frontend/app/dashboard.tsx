import { useEffect, useState } from "react";
import {
  Clapperboard,
  Video,
  RefreshCw,
  ChevronDown,
  History,
  Clock3,
  ShieldCheck,
} from "lucide-react";
import {
  api,
  ApiError,
  actions,
  message,
  type Stats,
  type Metrics,
  type Trace,
} from "./remote";
import "./dashboard.css";

const tips: Record<string, string> = {
  找不到视频: "换用完整片名，或在手机选择其他视频类型。",
  播放受阻: "检查 Mac 播放窗口中的登录、广告或播放权限，再从手机重试。",
  榜单不可用: "稍后重试，或直接输入电影名。",
  客户端未就绪:
    "检查腾讯会议是否已登录、首页是否被遮挡。先核对有无正在进行的会议。",
  结果未确认: "先查看 Mac 的实际结果，避免重复操作。",
  确认超时: "如仍需执行，请在手机上重新申请。",
  本人取消: "已取消的操作不会自动重试。",
  服务重启: "在 Mac 上核对中断前的结果。",
  设备授权: "在 Mac 和手机核对配对状态。",
  设备断连: "确认设备在同一 Wi-Fi 下，等待重新连接。",
  模型不可用: "可使用手机的直接点播和会议入口。",
  音视频设置: "核对腾讯会议的麦克风与摄像头设置。",
};
function Metric({
  data: m,
  meeting = false,
}: {
  data: Metrics;
  meeting?: boolean;
}) {
  const parts = [
    ["已核实", m.verified, "verified"],
    ...(meeting ? [["仅单击", m.clicked, "sent"] as const] : []),
    ["未成功或取消", m.ended - m.verified - m.clicked, "stopped"],
    ["待处理", m.pending, "pending"],
    ["执行中", m.running, "running"],
  ] as const;
  return (
    <article className="metric">
      <div className="metricTop">
        <h2>
          {meeting ? <Video /> : <Clapperboard />}
          {meeting ? "腾讯会议" : "电影点播"}
        </h2>
        <span>
          共 <b>{m.total}</b> 次
        </span>
      </div>
      <div className="numbers">
        <div>
          <span>已核实成功率</span>
          <b>
            {m.rate === null ? "—" : Number((m.rate * 100).toFixed(1)) + "%"}
          </b>
          <small>
            已核实 {m.verified} / 已结束 {m.ended}
          </small>
        </div>
        <div>
          <span>完成耗时中位数</span>
          <b>
            {m.median_seconds === null ? (
              "—"
            ) : (
              <>
                {m.median_seconds === 0 ? "<1" : m.median_seconds}
                <em> 秒</em>
              </>
            )}
          </b>
          <small>
            {m.receipts ? "收到 " + m.receipts + " 条成功回执" : "暂无成功回执"}
          </small>
        </div>
      </div>
      <div className="segments" aria-hidden="true">
        {parts.map(([name, n, tone]) =>
          n > 0 ? (
            <span key={name} className={tone} style={{ flex: n }} />
          ) : null,
        )}
      </div>
      <div className="legend">
        {parts.map(([name, n, tone]) => (
          <span key={name}>
            <span className={tone} />
            {name} <b>{n}</b>
          </span>
        ))}
      </div>
    </article>
  );
}
function Timeline({ trace }: { trace: Trace }) {
  const steps = trace.timeline.filter(
    (event, i, all) =>
      i === 0 ||
      event.state !== all[i - 1].state ||
      event.stamp !== all[i - 1].stamp,
  );
  return (
    <li>
      {trace.parent && <span>再次尝试</span>}
      {steps.length === 0
        ? "暂无步骤记录"
        : steps.map((event, i) => (
            <span key={i}>
              <time>
                {new Date(event.stamp * 1000).toLocaleTimeString("zh-CN", {
                  hour12: false,
                })}
              </time>
              {actions[event.state]}
            </span>
          ))}
    </li>
  );
}
function Breakdown({ stats }: { stats: Stats }) {
  const rows = (["film", "meeting"] as const)
    .flatMap((k) =>
      Object.entries(stats[k].failures).map(([reason, traces]) => ({
        kind: k === "film" ? "电影" : "会议",
        reason,
        traces,
      })),
    )
    .sort((a, b) => b.traces.length - a.traces.length);
  return (
    <article className="breakdown">
      <div className="metricTop">
        <h2>
          <History />
          未成功与取消
        </h2>
        <span>按次数排序</span>
      </div>
      {!rows.length && <p>今天还没有受阻、未确认或取消的任务。</p>}
      {rows.map(({ kind, reason, traces }) => (
        <details key={kind + reason}>
          <summary>
            <span>{kind}</span>
            {reason}
            <b>{traces.length} 次</b>
            <ChevronDown size={18} />
          </summary>
          <div className="steps">
            <p>{tips[reason] || "请在 Mac 查看具体提示，核对结果后再操作。"}</p>
            <ol aria-label={reason + "时间线，最新在前"}>
              {[...traces].reverse().map((t) => (
                <Timeline key={t.id} trace={t} />
              ))}
            </ol>
          </div>
        </details>
      ))}
    </article>
  );
}
export function Dashboard({ offline }: { offline: boolean }) {
  const [stats, set] = useState<Stats>(),
    [error, fail] = useState(""),
    [busy, loading] = useState(true),
    [revision, refresh] = useState(0),
    [updated, stamp] = useState("");
  useEffect(() => {
    if (offline) return;
    let alive = true,
      timer: ReturnType<typeof setTimeout>,
      turn = 0;
    async function read() {
      if (!alive || document.hidden) return;
      const current = ++turn;
      try {
        const value = await api<Stats>("admin/stats");
        if (!alive || turn !== current) return;
        set(value);
        fail("");
        stamp(new Date().toLocaleTimeString("zh-CN", { hour12: false }));
      } catch (e) {
        if (!alive || turn !== current) return;
        if (e instanceof ApiError && e.status === 403) set(undefined);
        fail(message(e));
      } finally {
        if (alive && turn === current) {
          loading(false);
          timer = setTimeout(read, 5000);
        }
      }
    }
    function visible() {
      clearTimeout(timer);
      turn++;
      void read();
    }
    document.addEventListener("visibilitychange", visible);
    void read();
    return () => {
      alive = false;
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", visible);
    };
  }, [offline, revision]);
  return (
    <section className="dashboard" aria-label="本机统计">
      <div className="overview">
        <div>
          <h1>今日概览</h1>
          {stats && (
            <span>
              {stats.date.replaceAll("-", ".")} · {updated} 更新
            </span>
          )}
        </div>
        <button
          disabled={offline || busy}
          onClick={() => {
            loading(true);
            refresh((x) => x + 1);
          }}
        >
          <RefreshCw
            size={16}
            className={busy ? "animate-spin motion-reduce:animate-none" : ""}
          />
          {error ? "重试" : "刷新"}
        </button>
      </div>
      {error || offline ? (
        <p className="warning" role="alert">
          {offline ? "统计更新已暂停。" : error}
          {stats ? " 当前显示上次读取的数据。" : ""}
        </p>
      ) : !stats ? (
        <p role="status">正在读取今日统计…</p>
      ) : null}
      {stats && (
        <>
          {stats.film.total + stats.meeting.total === 0 && (
            <p className="nothing">
              今天还没有任务。用已配对的手机点播一部电影试试。
            </p>
          )}
          <div className="metrics">
            <Metric data={stats.film} />
            <Metric data={stats.meeting} meeting />
          </div>
          <p className="explain">
            <Clock3 size={16} />
            等待选片或确认时计入待处理。「仅单击」计入已结束，不计入已核实。
          </p>
          <Breakdown stats={stats} />
        </>
      )}
      <footer>
        <ShieldCheck size={16} />
        仅限本机查看 · 按 Mac 当地时间统计
      </footer>
    </section>
  );
}
