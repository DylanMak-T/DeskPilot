export type Task = {
  id: string;
  state: string;
  repeatable?: boolean;
  choices?: { title: string; year: number }[];
  action: "film" | "join" | "create";
  meeting_code?: string | null;
  expires: number | null;
  detail: string;
  title: string;
  updated: number;
};
export type Session = {
  status: string;
  ai: boolean;
  device: string;
  pair_state: string;
  link: string;
  qr: string;
  code: string;
  task?: Task | null;
};
export const busy = (state?: string) =>
  [
    "queued",
    "choosing",
    "thinking",
    "search",
    "checking",
    "confirm",
    "joining",
    "creating",
    "rechecking",
    "waiting",
    "password",
  ].includes(state || "");
export const actions: Record<string, string> = {
  queued: "已受理",
  choosing: "等待选片",
  thinking: "识别中",
  search: "搜索中",
  checking: "核验中",
  unknown: "结果未确认",
  blocked: "操作受阻",
  success: "已开始播放",
  confirm: "等待确认",
  cancelled: "已取消",
  joining: "正在加入",
  creating: "正在准备开会",
  clicked: "已点击快速会议",
  rechecking: "正在核对原会议",
  waiting: "等候主持人批准",
  password: "需要会议密码",
};
export type Summary = Pick<
  Task,
  "id" | "action" | "state" | "title" | "updated"
>;
export type HistoryPage = { items: Summary[]; next: string | null };
export const headline = (task: Pick<Task, "action" | "state">) =>
  task.action === "create" && task.state === "success"
    ? "已创建会议"
    : task.action === "join" && task.state === "success"
      ? "已加入会议"
      : Object.hasOwn(actions, task.state)
        ? actions[task.state]
        : "状态待核对";

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
  ) {
    super(message);
  }
}
const record = (v: unknown): v is Record<string, unknown> =>
  typeof v === "object" && v !== null;
const uid = (v: unknown) => typeof v === "string" && /^[a-f0-9]{32}$/.test(v);
function summary(v: unknown) {
  return (
    record(v) &&
    uid(v.id) &&
    typeof v.title === "string" &&
    typeof v.updated === "number" &&
    typeof v.action === "string" &&
    ["film", "join", "create"].includes(v.action) &&
    typeof v.state === "string" &&
    Object.hasOwn(actions, v.state)
  );
}
function task(v: unknown) {
  return (
    record(v) &&
    summary(v) &&
    typeof v.detail === "string" &&
    (v.expires === null || typeof v.expires === "number") &&
    (v.state !== "confirm" || typeof v.expires === "number") &&
    (v.meeting_code == null ||
      (v.action === "create" &&
        v.state === "success" &&
        typeof v.meeting_code === "string" &&
        /^[0-9]{9,10}$/.test(v.meeting_code))) &&
    (v.repeatable === undefined || typeof v.repeatable === "boolean") &&
    (v.state !== "choosing" ||
      (Array.isArray(v.choices) &&
        v.choices.length > 0 &&
        v.choices.length <= 8 &&
        v.choices.every(
          (c) =>
            record(c) &&
            typeof c.title === "string" &&
            Number.isInteger(c.year),
        )))
  );
}
export type Trace = {
  id: string;
  parent: string | null;
  timeline: { stamp: number; state: string }[];
};
export type Metrics = {
  total: number;
  ended: number;
  verified: number;
  clicked: number;
  rate: number | null;
  pending: number;
  running: number;
  median_seconds: number | null;
  receipts: number;
  failures: Record<string, Trace[]>;
};
export type Stats = { date: string; film: Metrics; meeting: Metrics };
function count(n: unknown): n is number {
  return typeof n === "number" && Number.isSafeInteger(n) && n >= 0;
}
function metrics(v: unknown) {
  if (!record(v)) return false;
  const {
    total,
    ended,
    verified,
    clicked,
    rate,
    pending,
    running,
    receipts,
    median_seconds,
    failures,
  } = v;
  if (
    !count(total) ||
    !count(ended) ||
    !count(verified) ||
    !count(clicked) ||
    !count(pending) ||
    !count(running) ||
    !count(receipts) ||
    !record(failures) ||
    Array.isArray(failures)
  )
    return false;
  if (
    total !== ended + pending + running ||
    verified + clicked > ended ||
    receipts > verified ||
    rate !== (ended ? verified / ended : null)
  )
    return false;
  if (
    receipts === 0
      ? median_seconds !== null
      : typeof median_seconds !== "number" ||
        !Number.isFinite(median_seconds) ||
        median_seconds < 0
  )
    return false;
  let closed = verified + clicked;
  for (const items of Object.values(failures)) {
    if (!Array.isArray(items) || !items.length) return false;
    closed += items.length;
    if (
      !items.every(
        (t) =>
          record(t) &&
          uid(t.id) &&
          (t.parent === null || uid(t.parent)) &&
          Array.isArray(t.timeline) &&
          t.timeline.every(
            (e) =>
              record(e) &&
              count(e.stamp) &&
              typeof e.state === "string" &&
              Object.hasOwn(actions, e.state),
          ),
      )
    )
      return false;
  }
  return closed === ended;
}
export function validResponse(path: string, data: unknown, post: boolean) {
  if (!record(data)) return false;
  if (path === "admin/stats")
    return (
      !post &&
      typeof data.date === "string" &&
      /^\d{4}-\d{2}-\d{2}$/.test(data.date) &&
      metrics(data.film) &&
      metrics(data.meeting)
    );
  if (["pair", "decision", "session"].includes(path)) {
    return (
      typeof data.status === "string" &&
      ["desktop", "unpaired", "active", "pending", "revoked"].includes(
        data.status,
      ) &&
      typeof data.ai === "boolean" &&
      ["device", "pair_state", "code", "link", "qr"].every(
        (k) => typeof data[k] === "string",
      ) &&
      (data.task == null || task(data.task))
    );
  }
  if (path.endsWith("/received")) return data.received === true;
  if (!post && path.split("?")[0] === "tasks")
    return (
      Array.isArray(data.items) &&
      data.items.length <= 10 &&
      data.items.every(summary) &&
      (data.next === null || uid(data.next))
    );
  return task(data);
}
export const pollDelay = (session: Session | undefined, failures: number) =>
  failures
    ? Math.min(1100 * 2 ** (failures - 1), 12000)
    : session?.status === "active" && !busy(session.task?.state)
      ? 5000
      : 1100;
export function message(e: unknown) {
  return e instanceof ApiError
    ? e.message
    : "连接中断，请先查看电脑和任务状态。";
}
export async function api<T>(path: string, body?: object): Promise<T> {
  const response = await fetch("/api/v1/" + path, {
    method: body ? "POST" : "GET",
    headers: body ? { "Content-Type": "application/json" } : {},
    body: body ? JSON.stringify(body) : undefined,
    cache: "no-store",
    signal: AbortSignal.timeout(4500),
  });
  const data = await response.json();
  if (!response.ok)
    throw new ApiError(
      response.status,
      data?.error?.code || "request",
      typeof data?.error?.message === "string"
        ? data.error.message
        : "电脑未响应",
    );
  if (!validResponse(path, data, !!body))
    throw new ApiError(
      502,
      "invalid",
      "暂时无法核对状态，请在 Mac 上查看结果。",
    );
  return data;
}
