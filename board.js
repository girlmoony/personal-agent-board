"use strict";
const $ = (s) => document.querySelector(s),
  $$ = (s) => Array.from(document.querySelectorAll(s));
const names = Object.assign(Object.create(null), { all: "所有人", me: "我" });
let agents = [];
const states = {
  doing: "进行中",
  queued: "待接手",
  blocked: "受阻",
  done: "已完成",
  cancelled: "已取消",
  approved: "已同意",
  rejected: "已拒绝",
};
const icons = {
  draft: "M12 4H4v16h16v-8M8 16l4-1 9-9-3-3-9 9zM15 6l3 3",
  chat: "M4 5h16v12H9l-5 4z M8 9h8 M8 13h5",
  inbox: "M3 13l3-8h12l3 8v6H3z M3 13h5l2 3h4l2-3h5",
  check: "M20 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h10 M8 11l4 4 9-10",
  plus: "M12 5v14M5 12h14",
  close: "M6 6l12 12M6 18L18 6",
  search: "M17 10a7 7 0 1 1-14 0a7 7 0 0 1 14 0M15 15l6 6",
  plug: "M5 14l-2 2v5h5l3-3M12 10l-3 3M16 14l-3 3M9 9l6 6 4-4-6-6zM15 7l4-4M18 10l4-4",
  gear: "M3 6h4m4 0h10M3 18h10m4 0h4M7 3h4v6H7zM13 15h4v6h-4z",
  list: "M4 5l1 1 2-2M10 5h10M4 12l1 1 2-2M10 12h10M4 19l1 1 2-2M10 19h10",
  send: "M3 4l18 8-18 8 3-8zM6 12h15",
  menu: "M3 5h18M3 12h18M3 19h18",
  down: "M12 4v16M5 13l7 7 7-7",
  reply: "M9 5l-6 6 6 6M3 11h11q6 0 6 7",
  codex: "M8 5l-6 7 6 7M16 5l6 7-6 7M14 4l-4 16",
  claude: "M12 2v20M2 12h20M5 5l14 14M5 19L19 5M3 8l18 8M8 3l8 18M3 16l18-8M8 21l8-18",
  gemini: "M12 2Q11 11 2 12Q11 13 12 22Q13 13 22 12Q13 11 12 2Z",
};
function el(tag, cls = "", text = "") {
  const x = document.createElement(tag);
  if (cls) x.className = cls;
  if (text !== null) x.textContent = text;
  return x;
}
function icon(name) {
  const ns = "http://www.w3.org/2000/svg",
    x = document.createElementNS(ns, "svg"),
    p = document.createElementNS(ns, "path");
  x.setAttribute("viewBox", "0 0 24 24");
  x.setAttribute("aria-hidden", "true");
  x.classList.add("ico");
  p.setAttribute("d", icons[name]);
  x.append(p);
  return x;
}
function avatar(a) {
  const known = ["me", "codex", "claude", "gemini"].includes(a);
  const x = el("span", "ava " + (known ? a : "custom"));
  x.append(known && a !== "me" ? icon(a) : Array.from(names[a] || a)[0].toUpperCase());
  return x;
}
function loadRoster() {
  agents = Object.keys(data.agents);
  for (const e of data.events) for (const id of [e.actor, e.to]) if (!names[id]) names[id] = id;
  Object.assign(names, data.agents);
  const target = $("#target"),
    last = target.value;
  target.replaceChildren(...["all", ...agents].map((a) => new Option(names[a], a)));
  target.value = agents.includes(last) ? last : "all";
  $(".caption span").textContent = agents.length + 1;
  $("#join").disabled = false;
}
function btn(s, fn, cls = "") {
  const x = el("button", cls, s);
  x.type = "button";
  x.onclick = fn;
  return x;
}
function box(cls, ...nodes) {
  const x = el("div", cls);
  x.append(...nodes);
  return x;
}
function crop(s, n = 60) {
  return s.length > n ? s.slice(0, n) + "…" : s;
}
function badge(status) {
  return el("span", "badge " + status, states[status] || "待审批");
}
function clock(t) {
  return new Date(t * 1000).toLocaleTimeString("zh-CN", {
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
}
function day(t) {
  let d = new Date(t * 1000);
  return d.toLocaleDateString("zh-CN", { year: "numeric", month: "long", day: "numeric" });
}
function age(t) {
  let n = Math.max(0, Math.floor(Date.now() / 1000) - t);
  return n < 60
    ? "刚刚"
    : n < 3600
      ? Math.floor(n / 60) + " 分钟前"
      : n < 86400
        ? Math.floor(n / 3600) + " 小时前"
        : Math.floor(n / 86400) + " 天前";
}
function when(t, relative = false) {
  const x = el("time", "", relative ? age(t) : clock(t));
  x.title = day(t) + " " + clock(t);
  if (relative) x.dataset.ts = t;
  return x;
}
function toast(s) {
  const x = $("#toast");
  x.hidden = false;
  x.textContent = s;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => (x.hidden = true), 3400);
}
$$("[data-icon]").forEach((x) => x.prepend(icon(x.dataset.icon)));
let data = { events: [], tasks: [], folder: "", key: "" },
  byId = new Map(),
  taskMap = new Map(),
  decisions = new Map();
let view = "all",
  taskId = null,
  reply = null,
  filter = "all",
  cursor = "",
  limit = 100,
  stopped = false,
  connected = false,
  lastRead = 0,
  reading = false;
let pollTimer,
  updating = false,
  sendBusy = false;
const ended = (t) => ["done", "cancelled"].includes(t.status);
const newest = () => data.events.at(-1)?.id || 0;
const pending = () => data.events.filter((e) => e.kind === "request" && !decisions.has(e.id));
const inbox = (e) => e.to === "me" || (e.actor !== "me" && byId.get(e.reply_to)?.actor === "me");
const lastBy = (a) => data.events.findLast((e) => e.actor === a);
function relevant(e) {
  if (view === "task") {
    let t = taskMap.get(e.task_id);
    while (t) {
      if (t.id === taskId) return true;
      t = taskMap.get(t.parent_id);
    }
    return false;
  }
  if (view === "inbox") return inbox(e);
  if (view === "approval") return e.kind === "request" || e.kind === "decision";
  return view === "all" || e.actor === view || e.to === view;
}
function rail(id) {
  $("#shade").hidden = !id;
  for (const s of ["sidebar", "rail"]) $("#" + s).classList.toggle("expose", id === s);
}
$("#showSide").onclick = () => rail("sidebar");
$("#showTasks").onclick = () => rail("rail");
$$(".closeRail").forEach((b) => (b.onclick = () => rail("")));
window.addEventListener("resize", () => rail(""));
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") rail("");
});
function go(v, id = null) {
  view = v;
  taskId = id;
  reply = null;
  limit = 100;
  rail("");
  $("#search").value = "";
  $("#searchBox").hidden = true;
  $("#target").value = agents.includes(v) ? v : taskMap.get(id)?.owner || "all";
  render(true);
}
function refreshMembers() {
  const members = $("#members");
  members.replaceChildren();
  for (const a of ["me", ...agents]) {
    const x = btn("", () => go(a), view === a ? "active" : ""),
      last = lastBy(a),
      label = el("small");
    if (a === "me") label.textContent = "本机用户";
    else if (last) {
      const own = data.tasks.filter((t) => t.owner === a && !ended(t));
      const state = ["blocked", "doing", "queued"].find((s) => own.some((t) => t.status === s));
      label.append(state ? states[state] + " · " : "最近汇报 ", when(last.ts, true));
      x.title = own.map((t) => states[t.status] + " · " + t.title).join("\n") || "没有未完成的任务";
    } else label.textContent = "未报到";
    x.append(avatar(a), box("", el("strong", "", names[a]), label));
    members.append(x);
  }
  $$("#views button").forEach((b) => b.classList.toggle("active", b.dataset.view === view));
  const missing = pending().length;
  $("#todoN").textContent = missing || "";
  $("#inboxN").textContent = data.events.filter(inbox).length || "";
  $("#inboxN").title = "收到的定向消息总数";
  $("#todoN").title = "未处理的审批请求";
  $("#pending").hidden = !missing;
  $("#pending").textContent = missing + " 项等待你审批  ·  查看最早一项 →";
  $("#pending").onclick = () => review(pending()[0]);
  document.title = (missing ? "(" + missing + ") " : "") + "Personal Agent Board";
}
function treeNode(t) {
  const b = btn("", () => go("task", t.id), "task" + (taskId === t.id ? " selected" : ""));
  const title = el("b", "", t.title);
  const holder = el("div", "branch"),
    meta = box(
      "tkMeta",
      el("span", "", "#" + t.id + "  " + (t.worker || names[t.owner])),
      badge(t.status),
    );
  b.append(meta, title);
  if (t.last || t.text) b.append(el("div", "desc", t.last || t.text));
  if (t.parent_id) {
    b.title = t.last || t.text || t.title;
  }
  holder.append(b);
  const kids = data.tasks.filter((q) => q.parent_id === t.id);
  if (kids.length) holder.append(box("nest", ...kids.map(treeNode)));
  if (!t.parent_id) {
    const footer = box(
      "taskFoot",
      btn("查看详情", () => details(t)),
      when(t.updated, true),
    );
    holder.append(footer);
  }
  return holder;
}
function refreshTasks() {
  const tasks = data.tasks;
  const n = (label, fn) => box("", el("b", "", tasks.filter(fn).length), el("small", "", label));
  $("#counts").replaceChildren(
    n("进行中", (t) => t.status === "doing"),
    n("待接手", (t) => t.status === "queued"),
    n("受阻", (t) => t.status === "blocked"),
  );
  $("#counts").title = "包含主任务和子任务";
  const active = new Set(tasks.filter((t) => !ended(t)).map((t) => t.id));
  for (const t of tasks.slice().reverse()) if (active.has(t.id) && t.parent_id) active.add(t.parent_id);
  const roots = tasks
    .filter((t) => !t.parent_id && (filter === "all" || (filter === "open") === active.has(t.id)))
    .sort(
      (a, b) =>
        Number(active.has(b.id)) - Number(active.has(a.id)) || b.updated - a.updated || b.id - a.id,
    );
  const rail = $("#tasks");
  rail.replaceChildren(...roots.map((t) => box("tree", treeNode(t))));
  if (!roots.length)
    rail.append(
      box(
        "empty",
        el("b", "", filter === "all" ? "还没有任务" : "没有符合条件的任务"),
        btn("派发新任务", assign, "outlined"),
      ),
    );
}
function context() {
  const t = taskMap.get(taskId),
    x = $("#context");
  x.hidden = !reply && !t;
  x.querySelector("span").textContent = reply
    ? "回复 " + names[reply.actor] + " · " + crop(reply.text || reply.title)
    : t
      ? "关联任务 #" + t.id + " · " + t.title
      : "";
}
function jump(e) {
  if (!e) return;
  view = "all";
  taskId = null;
  reply = null;
  $("#target").value = "all";
  $("#search").value = "";
  $("#searchBox").hidden = true;
  limit = Math.max(100, data.events.length - data.events.findIndex((x) => x.id === e.id) + 4);
  render(false);
  const dest = $("#m" + e.id);
  dest?.scrollIntoView({ block: "center" });
  dest?.classList.add("focused");
  setTimeout(() => dest?.classList.remove("focused"), 1600);
}
function entry(e) {
  const x = el("article", "item");
  x.id = "m" + e.id;
  const content = el("div", "entry");
  const head = box("who", el("b", "", names[e.actor]));
  if (e.worker && taskMap.get(e.task_id)?.owner === e.actor)
    head.append(el("small", "", "/ " + e.worker));
  if (e.to !== "all" && e.to !== e.actor) head.append(el("small", "", "→ " + names[e.to]));
  head.append(when(e.ts));
  const r = btn(
    "回复",
    () => {
      reply = e;
      $("#target").value = e.actor === "me" ? (e.to === "me" ? "all" : e.to) : e.actor;
      context();
      $("#body").focus();
    },
    "reply",
  );
  r.prepend(icon("reply"));
  head.append(r);
  content.append(head);
  const orig = byId.get(e.reply_to);
  if (orig)
    content.append(
      btn(names[orig.actor] + " · " + crop(orig.text || orig.title), () => jump(orig), "quote"),
    );
  if (e.task_id) {
    const m = box("meta");
    if (e.status && e.kind !== "decision") m.append(badge(e.status));
    m.append(btn("#" + e.task_id + "  " + e.title, () => go("task", e.task_id)));
    content.append(m);
  }
  if (e.kind === "request") {
    let answer = decisions.get(e.id);
    const q = box("review", badge(answer?.status || "pending"), el("p", "", e.text));
    q.append(
      answer
        ? btn("查看决定", () => jump(answer), "outlined")
        : btn("处理审批", () => review(e), "accent"),
    );
    content.append(q);
  } else {
    if (e.kind === "decision") content.append(badge(e.status));
    if (e.text) content.append(el("p", "", e.text));
  }
  x.append(avatar(e.actor), content);
  return x;
}
function bottom() {
  const feed = $("#scroller");
  feed.scrollTop = feed.scrollHeight;
  $("#toBottom").hidden = true;
}
function stream(end) {
  const term = $("#search").value.trim().toLowerCase(),
    stream = $("#stream"),
    feed = $("#scroller");
  const rows = data.events.filter(
    (e) =>
      relevant(e) &&
      (!term ||
        [
          e.text,
          e.title,
          e.worker,
          names[e.actor],
          names[e.to],
          states[e.status],
          e.task_id ? "#" + e.task_id : "",
        ]
          .join(" ")
          .toLowerCase()
          .includes(term)),
  );
  const where = feed.scrollTop;
  stream.replaceChildren();
  let lastDay = "";
  $("#taskBar").hidden = view !== "task" || !taskMap.has(taskId);
  if (!$("#taskBar").hidden)
    $("#taskBar").replaceChildren(
      btn("← 全部动态", () => go("all"), "plain"),
      btn("任务详情与状态", () => details(taskMap.get(taskId)), "outlined"),
    );
  if (rows.length > limit)
    stream.append(
      btn(
        "加载更早的消息",
        () => {
          const h = feed.scrollHeight;
          limit += 100;
          streamUpdate();
          feed.scrollTop += feed.scrollHeight - h;
        },
        "plain",
      ),
    );
  if (!rows.length) {
    const idle = agents.includes(view) && !lastBy(view) && !term;
    const pane = box(
      "empty",
      el(
        "b",
        "",
        term
          ? "没有匹配的消息"
          : idle
            ? names[view] + " 尚未报到"
            : view === "approval"
              ? "还没有审批请求"
              : "暂无消息",
      ),
      el(
        "p",
        "",
        term
          ? "试试不同的关键词。"
          : idle
            ? "复制接入提示，发给对应的本机会话。"
            : view === "approval"
              ? "Agent 提交的请求与决定会显示在这里。"
              : "可以在下方发送第一条消息。",
      ),
    );
    if (idle) pane.append(btn("连接 " + names[view], () => join(view), "outlined"));
    stream.append(pane);
  }
  const ordered = rows.slice(-limit);
  for (const e of ordered) {
    const d = day(e.ts);
    if (lastDay !== d) {
      lastDay = d;
      stream.append(el("div", "day", d === day(Date.now() / 1000) ? "今天 · " + d : d));
    }
    stream.append(entry(e));
  }
  if (end) bottom();
  else feed.scrollTop = where;
}
const streamUpdate = () => stream(false);
function render(end = false) {
  refreshMembers();
  refreshTasks();
  context();
  const t = taskMap.get(taskId),
    display = {
      all: "全部动态",
      approval: "审批记录",
      inbox: "发给我的",
      task: t ? "#" + t.id + "  " + t.title : "任务",
    };
  $("#title").textContent = display[view] || names[view];
  $("#subtitle").textContent =
    view === "task" && t
      ? names[t.owner] + (t.worker ? " / " + t.worker : "") + " · " + states[t.status] + " · 含子任务"
      : view === "all"
        ? data.demo
          ? "临时演示 · 虚构任务 · 退出后清空"
          : agents.length <= 4
            ? "你与 " + agents.map((a) => names[a]).join("、") + " 的共享记录"
            : "你与 " + agents.length + " 位 Agent 的共享记录"
        : view === "approval"
          ? pending().length + " 条待处理 · 决定仅作记录"
          : view === "inbox"
            ? "定向消息、回复与审批请求"
            : "该成员发出和收到的定向消息";
  stream(end);
}
function connectivity(ok) {
  connected = ok;
  $("#conn").classList.toggle("on", ok);
  $("#conn span").textContent = ok
    ? "本机已连接 · 每 2 秒更新"
    : stopped
      ? "服务已停止"
      : "本机连接中断";
  $("#banner").hidden = ok;
  $("#banner").textContent = stopped
    ? "本机服务已停止。请重新启动服务后刷新页面。"
    : "暂时无法连接，保留上次记录，正在重试。";
  $("#send").disabled = !ok || sendBusy;
  $(".new").disabled = !ok;
}
async function poll(force = false) {
  if (stopped) return;
  if (reading) {
    if (force) {
      await reading;
      return poll(true);
    }
    return;
  }
  reading = (async () => {
    try {
      const res = await fetch("/api/state", {
        headers: { "X-Board": "ui", "X-Cursor": force ? "" : cursor },
        signal: AbortSignal.timeout(6500),
      });
      if (!res.ok) throw Error("load");
      if (res.status !== 204) {
        const feed = $("#scroller"),
          atEnd = !cursor || feed.scrollHeight - feed.clientHeight - feed.scrollTop < 70;
        const previous = newest();
        const next = await res.json(),
          reload = next.key !== data.key;
        data = next;
        cursor = data.key + "." + newest();
        if (reload) loadRoster();
        byId = new Map(data.events.map((e) => [e.id, e]));
        taskMap = new Map(data.tasks.map((t) => [t.id, t]));
        decisions = new Map(
          data.events.filter((e) => e.kind === "decision").map((e) => [e.reply_to, e]),
        );
        render(atEnd);
        if (!atEnd && newest() > previous && data.events.some((e) => e.id > previous && relevant(e)))
          $("#toBottom").hidden = false;
      }
      connectivity(true);
      lastRead = Date.now();
    } catch {
      if (!stopped) connectivity(false);
    }
  })();
  try {
    await reading;
  } finally {
    reading = false;
  }
}
async function api(payload, route = "/api/post") {
  if (!connected) throw Error("本机服务未连接，请稍后重试。");
  const res = await fetch(route, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Board-Key": data.key },
    body: JSON.stringify(payload),
    signal: AbortSignal.timeout(20000),
  });
  const result = await res.json();
  if (!res.ok) throw Error(result.error || "写入失败，请先核对记录。");
  return result;
}
function explain(err) {
  return err instanceof TypeError || err.name === "TimeoutError"
    ? "暂时无法确认是否写入，请先核对记录。"
    : err.message;
}

const dlg = $("#dialog"),
  modal = $("#modal");
function dialog(title, ...nodes) {
  rail("");
  $("#err").textContent = "";
  $("#modalTitle").textContent = title;
  modal.replaceChildren(...nodes);
  if (!dlg.open) dlg.showModal();
}
function field(s, input) {
  const l = el("label", "", s);
  l.append(input);
  return l;
}
function area(placeholder, rows = 3) {
  const t = el("textarea");
  t.rows = rows;
  t.placeholder = placeholder;
  t.maxLength = 8000;
  return t;
}
function select(items, current) {
  const t = el("select");
  for (const k of Object.keys(items)) t.add(new Option(items[k], k));
  if (current && items[current]) t.value = current;
  return t;
}
function action(label, fn, cls = "accent") {
  const b = btn(
    label,
    async () => {
      if (updating) return;
      updating = true;
      b.disabled = true;
      $("#err").textContent = "";
      try {
        await fn();
      } catch (err) {
        $("#err").textContent = explain(err);
      } finally {
        updating = false;
        b.disabled = false;
      }
    },
    cls,
  );
  return b;
}
async function commit(payload) {
  const e = await api(payload);
  dlg.close();
  await poll(true);
  return e;
}
function assign() {
  const agent = select(data.agents, $("#target").value);
  const title = el("input");
  title.placeholder = "例如，核对周报的去重规则";
  title.maxLength = 120;
  const desc = area("目标、限制、交付物和需要同步的节点（选填）", 4);
  const save = action("确认分派", async () => {
    if (!title.value.trim()) throw Error("请填写任务名称。");
    const e = await commit({
      kind: "task",
      title: title.value.trim(),
      to: agent.value,
      text: desc.value.trim(),
    });
    filter = "all";
    filterActive();
    go("task", e.task_id);
    toast("已分派，等待 " + names[agent.value] + " 接手。");
  });
  dialog(
    "派发新任务",
    field("负责人", agent),
    field("任务名称", title),
    field("具体要求", desc),
    el("p", "muted", "任务全员可见。只登记待接手的任务，不会自动启动模型、花费额度或操作电脑。"),
    box("actions", save),
  );
  title.focus();
}
function details(t) {
  const s = select(statesForTask(), t.status),
    note = area("例如，先暂停，等客户确认字段后再继续。");
  function statesForTask() {
    return Object.fromEntries(
      ["queued", "doing", "blocked", "done", "cancelled"].map((k) => [k, states[k]]),
    );
  }
  const sub = el(
    "div",
    "muted",
    names[t.owner] +
      (t.worker ? " / " + t.worker : "") +
      " · " +
      day(t.updated) +
      " " +
      clock(t.updated),
  );
  const save = action("记录状态", async () => {
    if (!note.value.trim()) throw Error("请写明此次调整的原因。");
    await commit({ kind: "update", task_id: t.id, status: s.value, text: note.value.trim() });
    toast("状态已记录，不会启停模型进程。");
  });
  dialog(
    "任务 #" + t.id,
    sub,
    el("b", "wrap", t.title),
    el("div", "sample", [t.text, t.last].filter(Boolean).join("\n\n") || "暂无补充说明。"),
    field("调整状态", s),
    field("我的备注", note),
    el("p", "muted", "只反映板上的状态。若要中断正在运行的工作，请在对应客户端停止。"),
    box(
      "actions",
      btn(
        "查看动态",
        () => {
          dlg.close();
          go("task", t.id);
        },
        "outlined",
      ),
      save,
    ),
  );
}
function review(e) {
  const text = area("决定的理由或限制（选填）");
  const choose = (state) =>
    action(
      states[state] === "已同意" ? "同意本次" : "拒绝本次",
      async () => {
        await commit({ kind: "decision", reply_to: e.id, status: state, text: text.value.trim() });
        toast("已记录。不会自动执行任何操作。");
      },
      state === "approved" ? "accent" : "outlined",
    );
  dialog(
    "处理审批 #" + e.id,
    el(
      "p",
      "muted",
      names[e.actor] + (e.worker ? " / " + e.worker : "") + " · " + day(e.ts) + " " + clock(e.ts),
    ),
    el("div", "sample", e.text),
    field("补充意见", text),
    el(
      "p",
      "muted",
      "只记录对本次请求的决定，不可重复。转交资料、支出或对外操作仍须在对应对话中核对授权。",
    ),
    box("actions", choose("rejected"), choose("approved")),
  );
}
function copyButton(label, value) {
  const b = btn(
    label,
    async () => {
      try {
        await navigator.clipboard.writeText(value);
        b.textContent = "已复制";
        setTimeout(() => (b.textContent = label), 2200);
      } catch {
        const t = area("");
        t.value = value;
        modal.append(t);
        t.focus();
        t.select();
        $("#err").textContent = "请按 Ctrl+C 复制选中文字。";
      }
    },
    "outlined",
  );
  return b;
}
function folderRow() {
  const input = el("input", "path");
  input.value = data.folder;
  input.readOnly = true;
  input.setAttribute("aria-label", "消息板目录");
  input.onclick = () => input.select();
  return box("row", input, copyButton("复制路径", data.folder));
}
function join(a = agents[0]) {
  if (!data.key) return;
  if (data.demo) {
    dialog(
      "临时演示",
      el("p", "", "演示使用临时数据库。要接入自己的 Agent，请在项目目录运行 python server.py --open。"),
    );
    return;
  }
  const last = lastBy(a);
  const tabs = box(
    "options",
    ...agents.map((id) => btn(names[id], () => join(id), a === id ? "active" : "")),
  );
  const help =
    {
      codex: "Codex 本地项目",
      claude: "Claude Desktop 的 Code → Local",
      gemini: "Antigravity 的本地工作区",
    }[a] || "支持终端或 MCP 的本地客户端";
  const run = (data.windows ? ".\\agent.cmd " : "python3 agent.py ") + a;
  const prompt =
    "请用身份 " +
    a +
    " 接入当前项目的 Personal Agent Board，先阅读 AGENTS.md。若当前项目 personal_board 的身份正确，用 board_read 读板，成功后用 board_say 向 me 报到。否则在本项目根目录运行下面两行命令，第一行成功后才运行第二行。每次开始、遇阻、交接和结束都要汇报，子 Agent 由你挂到父任务下。仅同步非敏感进度。不要代替我审批，外发或花钱需我单独确认。\n\n" +
    run +
    " read --mine\n" +
    run +
    ' say "已读板，准备接收任务。" --to me';
  dialog(
    "连接主 Agent",
    tabs,
    el(
      "p",
      "muted",
      last
        ? "最近一次汇报在 " + day(last.ts) + " " + clock(last.ts) + "。这不代表持续在线。"
        : "还没有收到 " + names[a] + " 的汇报。",
    ),
    el("b", "", "1  在 " + help + " 中打开此文件夹"),
    folderRow(),
    el("p", "muted", "所有客户端都要打开同一个目录。复制的说明使用相对路径，不包含你的本机目录。"),
    el("b", "", "2  复制到对应的 Agent 对话，核对后发送"),
    el("div", "sample", prompt),
    box("actions", copyButton("复制接入说明", prompt)),
    el("p", "muted", "收到报到消息后，左栏会显示汇报时间。消息全员可见，客户端休眠时不会自动接单。"),
  );
}
function settings() {
  const save = btn(
    "导出记录",
    () => {
      const blob = new Blob([JSON.stringify({ events: data.events, tasks: data.tasks }, null, 2)], {
        type: "application/json",
      });
      const a = el("a");
      a.href = URL.createObjectURL(blob);
      a.download = "board-export-" + new Date().toISOString().slice(0, 10) + ".json";
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 30000);
    },
    "outlined",
  );
  const stop = btn(
    "停止服务",
    () => {
      dialog(
        "停止本机网页服务",
        el(
          "p",
          "",
          data.demo
            ? "停止后将清空本次临时演示。"
            : "停止后网页不再刷新，数据库保留。Agent 仍可在本机读写。运行 python server.py --open 可重新打开。",
        ),
        box(
          "actions",
          btn("取消", () => dlg.close(), "outlined"),
          action(
            "确认停止",
            async () => {
              await api({}, "/api/stop");
              stopped = true;
              clearInterval(pollTimer);
              connectivity(false);
              dlg.close();
            },
            "danger",
          ),
        ),
      );
    },
    "outlined",
  );
  dialog(
    "本机设置",
    el("b", "", "共享目录"),
    folderRow(),
    el(
      "p",
      "muted",
      data.demo
        ? "本次演示使用独立临时数据。退出服务后演示记录将清空。"
        : "数据保存在此处的 data/board.sqlite3。关闭网页不会停止服务，未发送的草稿会丢失。",
    ),
    el("b", "", "可见范围与授权"),
    el(
      "p",
      "muted",
      "所有成员都能看见板上消息。身份由本机工具声明，不是独立登录验证。请勿填写密钥或客户隐私。只有 Agent 自行汇报的动作会出现在这里。",
    ),
    el(
      "p",
      "muted",
      "已记录 " +
        data.events.length +
        " 条动态和 " +
        data.tasks.length +
        " 项任务。最近一次同步在 " +
        clock(lastRead / 1000) +
        "。",
    ),
    box("actions", save, stop),
  );
}
$("#closeDialog").onclick = () => dlg.close();
$("#settings").onclick = settings;
$("#join").onclick = () => join(agents.includes(view) ? view : agents[0]);
$(".new").onclick = assign;
$$("#views button").forEach((b) => (b.onclick = () => go(b.dataset.view)));
function filterActive() {
  $$("#filter button").forEach((b) => b.classList.toggle("active", b.dataset.filter === filter));
}
$$("#filter button").forEach(
  (b) =>
    (b.onclick = () => {
      filter = b.dataset.filter;
      filterActive();
      refreshTasks();
    }),
);
$("#searchToggle").onclick = () => {
  $("#searchBox").hidden = false;
  $("#search").focus();
};
$("#endSearch").onclick = () => {
  $("#searchBox").hidden = true;
  $("#search").value = "";
  stream(true);
};
$("#search").oninput = () => {
  limit = 100;
  stream(true);
};
$("#toBottom").onclick = bottom;
$("#scroller").onscroll = () => {
  const x = $("#scroller");
  if (x.scrollHeight - x.scrollTop - x.clientHeight < 25) $("#toBottom").hidden = true;
};
$("#unreply").onclick = () => {
  if (reply) {
    reply = null;
    context();
  } else go("all");
};
$("#body").oninput = (e) => {
  const t = e.target;
  t.style.height = "auto";
  t.style.height = t.scrollHeight + "px";
};
$("#body").onkeydown = (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key === "Enter" && !e.isComposing) {
    e.preventDefault();
    $("#compose").requestSubmit();
  }
};
$("#compose").onsubmit = async (e) => {
  e.preventDefault();
  const input = $("#body"),
    text = input.value.trim();
  if (!text) {
    input.focus();
    return;
  }
  if (sendBusy) return;
  const p = { kind: "message", text, to: $("#target").value };
  if (reply) {
    p.reply_to = reply.id;
    if (reply.task_id) p.task_id = reply.task_id;
  } else if (taskId) p.task_id = taskId;
  sendBusy = true;
  $("#send").disabled = true;
  input.readOnly = true;
  try {
    const result = await api(p);
    input.value = "";
    input.style.height = "";
    reply = null;
    await poll(true);
    if (!relevant(result) || $("#search").value) go("all");
    else {
      context();
      bottom();
    }
    input.focus();
  } catch (e) {
    toast(explain(e));
  } finally {
    input.readOnly = false;
    sendBusy = false;
    $("#send").disabled = !connected;
  }
};
$("#send").disabled = true;
$(".new").disabled = true;
poll();
pollTimer = setInterval(() => poll(), 2000);
setInterval(() => {
  $$("time[data-ts]").forEach((x) => (x.textContent = age(Number(x.dataset.ts))));
}, 15000);
document.addEventListener("visibilitychange", () => {
  if (!document.hidden) poll();
});
