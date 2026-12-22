import { expect, it } from "vitest";
import { actions, busy } from "./remote";
it("核验期间不能重复提交", () => {
  for (const state of ["queued", "thinking", "search", "checking"])
    expect(busy(state)).toBe(true);
});
it("未确认与失败都不能显示成功", () => {
  for (const state of ["unknown", "blocked"]) {
    expect(busy(state)).toBe(false);
    expect(actions[state]).not.toMatch(/已开始播放/);
  }
});

import { headline } from "./remote";
it("等待和确认状态阻止第二次提交", () => {
  for (const state of ["confirm", "joining", "password", "waiting"]) {
    expect(busy(state)).toBe(true);
    expect(actions[state]).not.toContain("已加入");
  }
  expect(busy("cancelled")).toBe(false);
});
it("入会与播放的成功回执不能混用", () => {
  const t = {
    state: "success",
    expires: null,
    id: "test",
    title: "",
    detail: "",
    updated: 0,
  };
  expect(headline({ ...t, action: "join" })).toBe("已加入会议");
  expect(headline({ ...t, action: "film" })).toBe("已开始播放");
});
it("开会等待或重查时不能重发或误报成功", () => {
  const t = {
    action: "create" as const,
    expires: null,
    id: "test",
    title: "",
    detail: "",
    updated: 0,
  };
  for (const state of ["creating", "rechecking", "confirm"]) {
    expect(busy(state)).toBe(true);
    expect(headline({ ...t, state })).not.toContain("已创建");
  }
  expect(headline({ ...t, state: "success" })).toBe("已创建会议");
  expect(headline({ ...t, state: "unknown" })).toBe("结果未确认");
});
it("选择前不播放，不能重复提交", () => {
  expect(busy("choosing")).toBe(true);
  expect(actions.choosing).toBe("等待选片");
});
it("一键开会回执只表示已点击", () => {
  expect(actions.clicked).toBe("已点击快速会议");
  expect(busy("clicked")).toBe(false);
});

import { validResponse, pollDelay, type Session } from "./remote";
const item = {
  id: "a".repeat(32),
  action: "film",
  title: "",
  state: "success",
  updated: 123,
};
it("历史记录校验编号、游标和分页大小", () => {
  expect(validResponse("tasks", { items: [item], next: null }, false)).toBe(
    true,
  );
  expect(
    validResponse("tasks?before=abc", { items: [item], next: "../" }, false),
  ).toBe(false);
  expect(
    validResponse("tasks", { items: Array(11).fill(item), next: null }, false),
  ).toBe(false);
});
it("未知状态和损坏的选片响应不能执行", () => {
  const t = { ...item, detail: "", expires: null };
  expect(validResponse("tasks", t, true)).toBe(true);
  for (const state of ["new", "toString", "choosing", "confirm"])
    expect(validResponse("tasks", { ...t, state }, true)).toBe(false);
  expect(headline({ ...t, action: "film", state: "toString" })).toBe(
    "状态待核对",
  );
  expect(
    validResponse("tasks", { ...t, meeting_code: "000000000" }, true),
  ).toBe(false);
});
it("完成后只保留低频连接检查，断线退避有上限", () => {
  const s = {
    status: "active",
    ai: true,
    code: "",
    device: "",
    pair_state: "",
    link: "",
    qr: "",
  } satisfies Session;
  expect(pollDelay(s, 0)).toBe(5000);
  expect(
    pollDelay(
      {
        ...s,
        task: {
          ...item,
          action: "film",
          state: "search",
          detail: "",
          expires: null,
        },
      },
      0,
    ),
  ).toBe(1100);
  expect(pollDelay(s, 3)).toBe(4400);
  expect(pollDelay(s, 8)).toBe(12000);
});

const empty = {
  total: 0,
  ended: 0,
  verified: 0,
  clicked: 0,
  rate: null,
  pending: 0,
  running: 0,
  median_seconds: null,
  receipts: 0,
  failures: {},
};
function stats(film: object, meeting: object = empty) {
  return validResponse(
    "admin/stats",
    { date: "2026-12-22", film, meeting },
    false,
  );
}
it("无任务或无回执时不显示零成功率或零用时", () => {
  expect(stats(empty)).toBe(true);
  expect(stats({ ...empty, rate: 0 })).toBe(false);
  expect(stats({ ...empty, median_seconds: 0 })).toBe(false);
});
it("两次核实、一次受阻、一次待选的分母是三", () => {
  const trace = {
    id: "f".repeat(32),
    parent: null,
    timeline: [{ stamp: 1, state: "blocked" }],
  };
  const sample = {
    ...empty,
    total: 4,
    ended: 3,
    pending: 1,
    verified: 2,
    rate: 2 / 3,
    receipts: 2,
    median_seconds: 2.5,
    failures: { 榜单不可用: [trace] },
  };
  expect(stats(sample)).toBe(true);
  expect(stats({ ...sample, rate: 0.5 })).toBe(false);
  expect(stats({ ...sample, failures: {} })).toBe(false);
  expect(
    stats({
      ...sample,
      failures: {
        error: [{ ...trace, timeline: [{ stamp: 1, state: "broken" }] }],
      },
    }),
  ).toBe(false);
});
it("单击一次只计入结束，不计入核实成功", () => {
  const click = { ...empty, total: 1, ended: 1, clicked: 1, rate: 0 };
  expect(stats(empty, click)).toBe(true);
  expect(stats(empty, { ...click, verified: 1, rate: 1 })).toBe(false);
});
