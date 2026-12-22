"use client";
import { useState, useEffect, useRef } from "react";
import Image from "next/image";
import {
  ArrowLeft,
  ArrowUp,
  ArrowUpLeft,
  Flame,
  Video,
  LogIn,
  History,
  ChevronRight,
  MicOff,
  VideoOff,
  Monitor,
  Wifi,
  ShieldCheck,
  ArrowRight,
  Smartphone,
  Film,
  Play,
  Check,
  LoaderCircle,
  Clapperboard,
  TriangleAlert,
  ScanLine,
} from "lucide-react";
import { Dashboard } from "./dashboard";
import { Records } from "./history";
import {
  api,
  ApiError,
  message,
  pollDelay,
  busy,
  headline,
  type Task,
  type Session,
} from "./remote";

function Lobster() {
  return (
    <svg
      viewBox="0 0 48 48"
      width="42"
      height="42"
      aria-hidden="true"
      fill="none"
      stroke="currentColor"
      strokeWidth="3.2"
      strokeLinecap="round"
    >
      <path d="M21 19Q18 8 12 6M27 19Q30 8 36 6M20 31Q9 31 8 23M28 31Q39 31 40 23M19 36L12 39M29 36L36 39" />
      <path
        fill="currentColor"
        stroke="none"
        d="M17 26q0-9 7-9t7 9l-3 11 4 7-8-2-8 2 4-7zM4 9l5 9 5-6q6 15-6 14Q-2 25 4 9m40 0-5 9-5-6q-6 15 6 14 10-1 4-17"
      />
      <path stroke="white" d="M21 25h.2M27 25h.2" />
    </svg>
  );
}
function Cinema() {
  return (
    <div className="art" aria-hidden="true">
      <svg viewBox="0 0 330 190" fill="none">
        <circle
          cx="160"
          cy="97"
          r="86"
          stroke="#ffffff22"
          strokeDasharray="3 7"
        />
        <circle cx="160" cy="97" r="66" stroke="#ffffff2a" />
        <path
          d="M36 58h16m-8-8v16M266 131h14m-7-7v14M242 28h10m-5-5v10"
          stroke="#ffe393"
          strokeWidth="3"
          strokeLinecap="round"
        />
        <g transform="rotate(-8 166 100)">
          <rect
            x="92"
            y="51"
            width="142"
            height="102"
            rx="14"
            fill="#102f2c"
            stroke="#102f2c"
            strokeWidth="9"
          />
          <rect
            x="86"
            y="42"
            width="142"
            height="102"
            rx="12"
            fill="#ff754e"
            stroke="#fff2d8"
            strokeWidth="5"
          />
          <path d="M90 62H225M90 124H225" stroke="#1b403e" strokeWidth="3" />
          <path
            d="M96 53H218M96 134H218"
            stroke="#ffe7c5"
            strokeWidth="7"
            strokeDasharray="10 9"
          />
          <path
            d="M148 77l26 16-26 16Z"
            fill="#fff3d9"
            stroke="#fff3d9"
            strokeLinejoin="round"
            strokeWidth="6"
          />
        </g>
        <g transform="rotate(13 226 134)">
          <rect
            x="204"
            y="89"
            width="48"
            height="83"
            rx="11"
            fill="#ffe39a"
            stroke="#183d38"
            strokeWidth="5"
          />
          <path
            d="M221 100h13M221 161h13"
            stroke="#183d38"
            strokeWidth="4"
            strokeLinecap="round"
          />
          <circle cx="228" cy="130" r="13" fill="#214844" />
          <path d="M225 124l9 6-9 6z" fill="white" />
        </g>
        <path
          d="M257 86q10 5 9 16m-6-26q16 8 15 24"
          stroke="#fff1c9"
          strokeWidth="4"
          strokeLinecap="round"
        />
      </svg>
    </div>
  );
}
function MeetingCode({ code }: { code: string }) {
  const [label, setLabel] = useState("复制会议号");
  async function copy() {
    try {
      await navigator.clipboard.writeText(code);
      setLabel("已复制会议号");
    } catch {
      setLabel("请长按上方号码复制");
    }
  }
  return (
    <div className="meetingCode">
      <small>会议号 · 仅本次配对可见</small>
      <strong>{code}</strong>
      <button className="secondary" onClick={copy}>
        {label}
      </button>
    </div>
  );
}
function Result({ task, offline }: { task: Task; offline: boolean }) {
  const meeting = task.action !== "film",
    running = busy(task.state),
    ok = task.state === "success" || task.state === "clicked",
    cancelled = task.state === "cancelled";
  return (
    <section
      aria-live="polite"
      className={"result " + (ok ? "done" : running || cancelled ? "" : "warn")}
    >
      <div className="row">
        {running ? (
          <LoaderCircle className="animate-spin motion-reduce:animate-none" />
        ) : ok || cancelled ? (
          <Check />
        ) : (
          <TriangleAlert />
        )}
        <b>{headline(task)}</b>
        <time>
          {new Date(task.updated * 1000).toLocaleTimeString("zh-CN", {
            hour12: false,
          })}
        </time>
      </div>
      <p>{task.title || task.detail}</p>
      {meeting && task.title && <p>{task.detail}</p>}
      {!offline &&
        task.state === "success" &&
        task.action === "create" &&
        task.meeting_code && <MeetingCode code={task.meeting_code} />}
      {ok && !meeting && <small>哔哩哔哩 · {task.detail}</small>}
    </section>
  );
}
export default function Home() {
  const [s, set] = useState<Session>(),
    [offline, disconnect] = useState(false),
    [err, error] = useState(""),
    [sending, send] = useState(false);
  const [code, input] = useState(""),
    [text, write] = useState(""),
    [kind, pick] = useState("预告片"),
    [tab, mode] = useState<number | null>(null);
  const [approvedTask, approve] = useState("");
  const [slow, wait] = useState(false);
  const received = useRef(""),
    locked = useRef(false),
    device = useRef("");
  const [checking, check] = useState(false);
  const [sync, refresh] = useState(0);
  const revision = useRef(0),
    request = useRef({ value: "", id: "" });
  useEffect(() => {
    let alive = true,
      failures = 0,
      sequence = 0,
      timer: ReturnType<typeof setTimeout>;
    async function poll() {
      if (document.hidden || !alive) return;
      const id = revision.current,
        turn = ++sequence;
      let state: Session | undefined;
      try {
        const next = await api<Session>("session");
        if (
          alive &&
          turn === sequence &&
          id === revision.current &&
          !locked.current
        ) {
          failures = 0;
          state = next;
          if (
            device.current &&
            (next.status !== "active" || next.device !== device.current)
          ) {
            mode(0);
            write("");
            approve("");
            error("");
            request.current = { value: "", id: "" };
          }
          device.current = next.status === "active" ? next.device : "";
          set(next);
          disconnect(false);
          if (
            next.task?.state === "success" &&
            received.current !== next.task.id
          ) {
            const uid = next.task.id;
            received.current = uid;
            void api("tasks/" + uid + "/received", {}).catch(() => {
              if (received.current === uid) received.current = "";
            });
          }
          wait(
            Boolean(
              next.task &&
              next.task.state !== "confirm" &&
              next.task.state !== "choosing" &&
              busy(next.task.state) &&
              Date.now() / 1000 - next.task.updated > 15,
            ),
          );
        }
      } catch {
        if (
          alive &&
          turn === sequence &&
          id === revision.current &&
          !locked.current
        ) {
          failures++;
          disconnect(true);
        }
      }
      if (alive && turn === sequence && !document.hidden)
        timer = setTimeout(poll, pollDelay(state, failures));
    }
    function visible() {
      clearTimeout(timer);
      sequence++;
      if (!document.hidden) void poll();
    }
    document.addEventListener("visibilitychange", visible);
    poll();
    return () => {
      document.removeEventListener("visibilitychange", visible);
      alive = false;
      clearTimeout(timer);
    };
  }, [sync]);
  const desk = s?.status === "desktop",
    pending = s?.status === "pending" || s?.pair_state === "pending",
    active = s?.status === "active" || s?.pair_state === "active";
  const field = useRef<HTMLInputElement>(null);
  const selected = tab ?? 0,
    home = selected === 0 && s?.ai,
    joinTab = selected === 2,
    createTab = selected === 3,
    isCreate = s?.task?.action === "create",
    direct = !createTab && !joinTab && (selected === 1 || !s?.ai),
    confirming = s?.task?.state === "confirm",
    working = busy(s?.task?.state);
  const screen = !s
    ? "loading"
    : desk
      ? "desktop"
      : !active
        ? s.status
        : confirming
          ? "confirm"
          : s.task?.state === "choosing"
            ? "select"
            : String(selected);
  const previous = useRef("");
  useEffect(() => {
    const from = previous.current;
    previous.current = screen;
    if (!from || from === "loading" || desk) return;
    const target =
      screen === "0" && from === "4"
        ? ".historyLink"
        : screen === "1" || screen === "2"
          ? "#film"
          : ".confirmation h2, .records h1, .back, .headline h1, .join h2, .tab";
    const node = document.querySelector<HTMLElement>(target);
    if (node) {
      if (node.matches("h1,h2")) node.tabIndex = -1;
      node.focus();
    }
  }, [screen, desk]);
  useEffect(() => {
    if (err)
      document
        .getElementById("actionError")
        ?.scrollIntoView({ block: "nearest" });
  }, [err]);
  async function action(path: string, data: object) {
    if (locked.current || offline) return;
    locked.current = true;
    const pendingCheck = setTimeout(() => check(true), 2000);
    send(true);
    error("");
    revision.current++;
    try {
      if (
        path === "quick-meeting" ||
        path === "tasks" ||
        path.startsWith("tasks/")
      ) {
        const t = await api<Task>(path, data);
        set((old) => (old ? { ...old, task: t } : old));
        mode(0);
        wait(false);
        request.current = { value: "", id: "" };
        write("");
      } else {
        set(await api<Session>(path, data));
        input("");
      }
    } catch (e) {
      error(message(e));
      if (e instanceof ApiError && [400, 413, 422].includes(e.status)) {
        document
          .querySelector<HTMLElement>(".compose input,#film,.join input")
          ?.focus();
      }
      if (!(e instanceof ApiError) || e.status >= 500) disconnect(true);
    } finally {
      clearTimeout(pendingCheck);
      check(false);
      locked.current = false;
      refresh((v) => v + 1);
      revision.current++;
      send(false);
    }
  }
  function quickMeeting() {
    if (sending || offline || working) return;
    if (request.current.value !== "quick-meeting")
      request.current = { value: "quick-meeting", id: crypto.randomUUID() };
    void action("quick-meeting", {
      ref: request.current.id,
      action: "open_and_click",
    });
  }
  function issue(hot = false) {
    const data = {
      mode: hot
        ? "hot"
        : createTab
          ? "create"
          : joinTab
            ? "join"
            : direct
              ? "direct"
              : "ai",
      text: hot ? "热门电影" : createTab ? "立即创建腾讯会议" : text.trim(),
      kind,
    };
    const value = JSON.stringify(data);
    if (request.current.value !== value)
      request.current = { value, id: crypto.randomUUID() };
    action("tasks", { ...data, ref: request.current.id });
  }
  return (
    <main className={desk ? "wide" : ""}>
      <header>
        <div className="brand">
          <Lobster />
          DeskPilot
        </div>
        <span className="status">
          <i className={offline || !s ? "off" : ""} />
          {offline
            ? "已断开"
            : !s
              ? "连接中"
              : desk
                ? "本机在线"
                : active
                  ? "已连接 Mac"
                  : "电脑在线"}
        </span>
      </header>
      {offline && (
        <p className="warning" role="alert">
          暂时连不上电脑，正在重连。请检查 Wi-Fi 和 Mac 电源。
        </p>
      )}
      {!s ? (
        <div className="loading">正在连接 Mac…</div>
      ) : desk ? (
        <>
          <article className={active ? "paired" : "pair"}>
            {!active && (
              <aside>
                <div className="label">
                  <Monitor /> 电脑端
                </div>
                <Cinema />
                <h1>
                  手机遥控，
                  <br />
                  Mac 执行。
                </h1>
                <p>
                  手机选片，电脑播放。
                  <br />
                  也可以加入会议或一键开会。
                </p>
              </aside>
            )}
            <div className="panel">
              {s.code ? (
                <>
                  <div className="label">
                    <ScanLine /> 连接手机
                  </div>
                  <h2>扫码配对</h2>
                  <p>手机连接相同的 Wi-Fi，用相机扫描下方二维码。</p>
                  <Image
                    unoptimized
                    className="qr"
                    src={s.qr}
                    width="166"
                    height="166"
                    alt="手机访问地址二维码"
                  />
                  <div className="address">{s.link}</div>
                  <div className="pin">
                    <span>手机输入配对码</span>
                    <strong>{s.code}</strong>
                  </div>
                  <small>
                    配对码每 3 分钟更新。首次使用请按启动说明信任本机证书。
                  </small>
                </>
              ) : (
                <>
                  <div className="label">
                    <Smartphone /> {pending ? "配对申请" : "我的设备"}
                  </div>
                  <h2>{pending ? "允许这部手机？" : "手机已连接"}</h2>
                  {pending && <p>请核对手机上的设备编号。一致后再允许配对。</p>}
                  <div className="pin">
                    <span>设备编号</span>
                    <strong>{s.device.slice(-6).toUpperCase()}</strong>
                  </div>
                  {pending && (
                    <button
                      disabled={sending || offline}
                      onClick={() =>
                        action("decision", { id: s.device, allow: true })
                      }
                    >
                      允许配对 <Check />
                    </button>
                  )}
                  <button
                    className="secondary"
                    disabled={sending || offline}
                    onClick={() => {
                      if (
                        pending ||
                        window.confirm(
                          "解除后手机将无法控制这台 Mac，播放窗口也会关闭。确认解除配对？",
                        )
                      )
                        void action("decision", { id: s.device, allow: false });
                    }}
                  >
                    {pending ? "拒绝请求" : "解除配对并关闭播放窗口"}
                  </button>
                </>
              )}
            </div>
          </article>
          <Dashboard offline={offline} />
        </>
      ) : active ? (
        <>
          {selected === 4 ? (
            offline ? (
              <button className="secondary" onClick={() => mode(0)}>
                返回遥控器
              </button>
            ) : (
              <Records key={s.device} back={() => mode(0)} />
            )
          ) : s.task?.state === "choosing" ? (
            <article className="control confirmation" aria-live="polite">
              <div className="label">
                <Film size={17} /> 等待选片
              </div>
              <h2>想看哪一部？</h2>
              <p>{s.task.detail}</p>
              {s.task.choices?.map((option, index) => (
                <button
                  className="secondary movieChoice"
                  key={index}
                  disabled={sending || offline}
                  onClick={() =>
                    action("tasks/" + s.task!.id + "/select", {
                      index,
                      version: s.task!.updated,
                    })
                  }
                >
                  <span>{option.title}</span>
                  <span>
                    {option.year} <Play size={14} />
                  </span>
                </button>
              ))}
              <small>
                点选后在 Mac 播放 ·{" "}
                {s.task.expires
                  ? new Date(s.task.expires * 1000).toLocaleTimeString(
                      "zh-CN",
                      { hour12: false },
                    )
                  : "10 分钟"}
                前有效
              </small>
              <button
                className="secondary"
                disabled={sending || offline}
                onClick={() =>
                  action("tasks/" + s.task!.id + "/select", {
                    index: null,
                    version: s.task!.updated,
                  })
                }
              >
                取消选片
              </button>
            </article>
          ) : confirming && s.task ? (
            <article className="control confirmation" aria-live="polite">
              <div className="label">
                <ShieldCheck size={17} /> 等待你的确认
              </div>
              <h2>{isCreate ? "立即开会？" : "加入腾讯会议？"}</h2>
              <p className="destination">
                <Monitor size={18} /> 已配对的 Mac
              </p>
              <p className="masked">
                {isCreate ? "创建腾讯会议" : s.task.title}
              </p>
              <div className="media">
                <span>
                  <MicOff size={16} />
                  须关闭麦克风
                </span>
                <span>
                  <VideoOff size={16} />
                  须关闭摄像头
                </span>
              </div>
              <p>
                {isCreate
                  ? "请将腾讯会议首页置于最前。确认后会移动 Mac 鼠标并单击一次，请暂时不要操作电脑。不邀请他人。"
                  : "请在 Mac 打开「加入会议」填写页，保持会议号为空，关闭麦克风和摄像头。无法核实两项都关闭时会停止。"}
              </p>
              {isCreate && (
                <label className="mediaConsent">
                  <input
                    type="checkbox"
                    checked={approvedTask === s.task.id}
                    disabled={sending || offline}
                    onChange={(e) =>
                      approve(e.target.checked ? s.task!.id : "")
                    }
                  />
                  我已在 Mac
                  系统设置中关闭腾讯会议的麦克风和相机权限，同意本次在本机识别腾讯会议窗口。
                </label>
              )}
              <small>
                {s.task.expires &&
                  new Date(s.task.expires * 1000).toLocaleTimeString("zh-CN", {
                    hour12: false,
                  })}{" "}
                前有效 · {isCreate ? "取消不会开会" : "修改号码请先取消"}
              </small>
              <button
                disabled={
                  sending || offline || (isCreate && approvedTask !== s.task.id)
                }
                onClick={() =>
                  action(
                    "tasks/" + s.task!.id + "/decision",
                    isCreate
                      ? { allow: true, visual_media_denied: true }
                      : { allow: true },
                  )
                }
              >
                <Video size={18} />
                {isCreate ? "确认开会" : "确认加入"}
              </button>
              <button
                className="secondary"
                disabled={sending || offline}
                onClick={() =>
                  action("tasks/" + s.task!.id + "/decision", { allow: false })
                }
              >
                取消
              </button>
            </article>
          ) : (
            <>
              {home ? (
                <>
                  <section className="pilot">
                    <div className="headline">
                      <h1>想让 Mac 做什么？</h1>
                      <Cinema />
                    </div>
                    <form
                      className="compose"
                      onSubmit={(e) => {
                        e.preventDefault();
                        if (text.trim() && !working) issue();
                      }}
                    >
                      <input
                        ref={field}
                        aria-label="点播或会议指令"
                        readOnly={sending}
                        aria-invalid={!!err}
                        aria-describedby={err ? "actionError" : undefined}
                        placeholder="输入电影或会议指令"
                        maxLength={100}
                        enterKeyHint="send"
                        autoComplete="off"
                        autoCorrect="off"
                        spellCheck={false}
                        value={text}
                        onChange={(e) => write(e.target.value)}
                      />
                      <button
                        aria-label="发送指令"
                        disabled={!text.trim() || offline || working || sending}
                      >
                        <ArrowUp size={23} />
                      </button>
                    </form>
                    <div className="examples" aria-label="点选示例后可编辑">
                      {[
                        ["流浪地球 2 预告片", "播放《流浪地球 2》的预告片"],
                        ["找部热门电影", "找一部热门电影播放"],
                        ["填写会议号", "帮我加入腾讯会议 "],
                        ["创建腾讯会议", "帮我创建一个腾讯会议"],
                      ].map(([label, value]) => (
                        <button
                          key={label}
                          onClick={() => {
                            write(value);
                            error("");
                            field.current?.focus();
                          }}
                          disabled={sending}
                        >
                          <ArrowUpLeft size={16} />
                          {label}
                        </button>
                      ))}
                    </div>
                  </section>
                  <div className="sectionTitle">
                    <h2>快捷操作</h2>
                    <button
                      disabled={sending || working}
                      onClick={() => {
                        mode(3);
                        write("");
                        error("");
                      }}
                    >
                      开会选项
                      <ChevronRight size={16} />
                    </button>
                  </div>
                  <div className="keys">
                    <button
                      disabled={sending || working}
                      onClick={() => {
                        mode(1);
                        write("");
                        error("");
                      }}
                    >
                      <Clapperboard />
                      直接点播
                    </button>
                    <button
                      disabled={sending || offline || working}
                      onClick={() => issue(true)}
                    >
                      <Flame />
                      热门选片
                    </button>
                    <button
                      disabled={sending || working}
                      onClick={() => {
                        mode(2);
                        write("");
                        error("");
                      }}
                    >
                      <LogIn />
                      加入会议
                    </button>
                    <button
                      className="quick"
                      disabled={sending || offline || working}
                      onClick={quickMeeting}
                    >
                      <Video />
                      一键开会
                    </button>
                  </div>
                  <div className="sectionTitle">
                    <h2>最近任务</h2>
                    <button
                      className="historyLink"
                      disabled={offline || sending || working}
                      onClick={() => {
                        error("");
                        mode(4);
                      }}
                    >
                      <History size={16} />
                      全部记录
                      <ChevronRight size={16} />
                    </button>
                  </div>
                  {!s.task && (
                    <div className="empty">还没有任务，试试上面的指令</div>
                  )}
                </>
              ) : (
                <>
                  {s.ai && (
                    <button
                      className="back"
                      onClick={() => {
                        mode(0);
                        error("");
                        write("");
                      }}
                    >
                      <ArrowLeft size={18} />
                      返回遥控器
                    </button>
                  )}
                  <article className="control">
                    <h1 className="manualTitle">
                      {!s.ai
                        ? "Mac 遥控器"
                        : createTab
                          ? "立即开会"
                          : joinTab
                            ? "加入腾讯会议"
                            : "直接点播"}
                    </h1>
                    {!s.ai && (
                      <div className="tabs">
                        {["智能指令", "直接点播", "加入会议", "立即开会"].map(
                          (v, i) => (
                            <button
                              className="tab"
                              key={v}
                              disabled={!i && !s.ai}
                              aria-pressed={
                                i ===
                                (createTab ? 3 : joinTab ? 2 : direct ? 1 : 0)
                              }
                              onClick={() => {
                                mode(i);
                                write("");
                                error("");
                              }}
                            >
                              {v}
                            </button>
                          ),
                        )}
                      </div>
                    )}
                    {!s.ai && <small>智能指令未配置，仍可使用手动入口。</small>}
                    <form
                      onSubmit={(e) => {
                        e.preventDefault();
                        if (createTab) quickMeeting();
                        else issue();
                      }}
                    >
                      {createTab ? (
                        <div className="creationIntro">
                          <p>
                            <Monitor size={18} /> 在已配对的 Mac 上发起腾讯会议
                          </p>
                          <p>
                            一键打开腾讯会议并单击「快速会议」。请暂时不要操作
                            Mac 鼠标，不会自动邀请他人或回传号码。
                          </p>
                        </div>
                      ) : (
                        <>
                          <label htmlFor="film">
                            {joinTab ? "会议号" : "电影名称"}
                          </label>
                          <textarea
                            id="film"
                            readOnly={sending}
                            aria-invalid={!!err}
                            aria-describedby={err ? "actionError" : undefined}
                            autoComplete="off"
                            autoCorrect="off"
                            spellCheck={false}
                            inputMode={joinTab ? "numeric" : "text"}
                            maxLength={joinTab ? 19 : 50}
                            rows={2}
                            value={text}
                            onChange={(e) => write(e.target.value)}
                            placeholder={
                              joinTab
                                ? "填写 9 或 10 位会议号"
                                : "例如：流浪地球 2"
                            }
                          />
                          {joinTab ? (
                            <p className="joinHint">
                              下一步核对尾号。请勿输入密码或邀请链接。
                            </p>
                          ) : (
                            <div className="chips">
                              {["预告片", "花絮", "片段"].map((v) => (
                                <button
                                  type="button"
                                  aria-pressed={kind === v}
                                  key={v}
                                  onClick={() => pick(v)}
                                >
                                  {v}
                                </button>
                              ))}
                            </div>
                          )}
                        </>
                      )}
                      <button
                        disabled={
                          (!createTab && !text.trim()) ||
                          offline ||
                          working ||
                          sending
                        }
                      >
                        {joinTab || createTab ? (
                          <Video size={18} />
                        ) : (
                          <Play size={18} fill="currentColor" />
                        )}
                        {working || sending
                          ? "正在处理"
                          : createTab
                            ? "一键开会"
                            : joinTab
                              ? "核对会议号"
                              : "在 Mac 上播放"}
                      </button>
                    </form>
                    {createTab && !working && (
                      <button
                        className="secondary"
                        disabled={offline || sending}
                        onClick={() => issue()}
                      >
                        查看开会请求
                      </button>
                    )}
                    {!s.ai && !createTab && !joinTab && !working && !text && (
                      <>
                        <button
                          className="secondary"
                          disabled={offline || sending}
                          onClick={quickMeeting}
                        >
                          <Video size={18} />
                          一键开会
                        </button>
                        <button
                          className="secondary"
                          disabled={offline || sending}
                          onClick={() => issue(true)}
                        >
                          看看热门电影
                        </button>
                      </>
                    )}
                    <small>
                      {createTab
                        ? "需要二次确认时可选「查看开会请求」。"
                        : joinTab
                          ? "会议号仅在本机处理，确认后交给腾讯会议。"
                          : "片名将用于哔哩哔哩搜索。"}
                    </small>
                  </article>
                </>
              )}
              {!s.ai && (
                <div className="sectionTitle">
                  <h2>最近任务</h2>
                  <button
                    className="historyLink"
                    disabled={offline || sending || working}
                    onClick={() => mode(4)}
                  >
                    全部记录
                    <ChevronRight size={16} />
                  </button>
                </div>
              )}
              <div className="receipt">
                {s.task && (
                  <Result key={s.task.id} task={s.task} offline={offline} />
                )}
                {s.task?.action === "film" && s.task.repeatable && !working && (
                  <button
                    className="secondary"
                    disabled={offline || sending}
                    onClick={() =>
                      action("tasks/" + s.task!.id + "/repeat", {})
                    }
                  >
                    {s.task.state === "success" ? "换一个" : "重试"}
                  </button>
                )}
                {isCreate && s.task?.state === "unknown" && (
                  <button
                    className="secondary"
                    disabled={offline || sending}
                    onClick={() =>
                      action("tasks/" + s.task!.id + "/recheck", {})
                    }
                  >
                    重新检查
                  </button>
                )}
                {slow && working && (
                  <p>进度暂未更新，请查看电脑是否需要操作。</p>
                )}
              </div>
            </>
          )}
        </>
      ) : (
        <article className="control join">
          <div className="label">
            <Wifi /> 局域网配对
          </div>
          <h2>{pending ? "等待电脑确认" : "连接你的 Mac"}</h2>
          {pending ? (
            <>
              <p>请在 Mac 上核对设备编号，然后点「允许配对」。</p>
              <div className="pin">
                <span>设备编号</span>
                <strong>{s.device.slice(-6).toUpperCase()}</strong>
              </div>
            </>
          ) : (
            <form
              onSubmit={(e) => {
                e.preventDefault();
                action("pair", { code });
              }}
            >
              <p>
                {s.status === "revoked"
                  ? "授权已撤销，请重新配对。"
                  : "输入电脑上显示的 6 位配对码。"}
              </p>
              <input
                aria-label="配对码"
                aria-invalid={!!err}
                aria-describedby={err ? "actionError" : undefined}
                autoComplete="off"
                inputMode="numeric"
                maxLength={6}
                placeholder="000000"
                value={code}
                onChange={(e) => input(e.target.value.replace(/\D/g, ""))}
              />
              <button disabled={offline || sending || code.length !== 6}>
                请求配对 <ArrowRight />
              </button>
            </form>
          )}
        </article>
      )}
      {sending && (
        <p role="status" className="sending">
          {checking ? "正在核对电脑是否收到，请勿重复提交。" : "正在发送…"}
        </p>
      )}
      {err && (
        <p role="alert" id="actionError" className="warning">
          {err}
        </p>
      )}
      {!desk && (
        <footer>
          <ShieldCheck size={16} />
          {home &&
          active &&
          !desk &&
          !confirming &&
          s?.task?.state !== "choosing"
            ? "仅发送脱敏指令给 DeepSeek"
            : "仅限已授权设备 · 同一 Wi-Fi 下使用"}
        </footer>
      )}
    </main>
  );
}
