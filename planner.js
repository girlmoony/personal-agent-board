"use strict";

const get = (id) => document.getElementById(id);
const steps = [...document.querySelectorAll("[data-step]")];
const fields = ["goal", "notes", "draft", "review"];
const roles = ["起草人", "复核人", "汇总人"];
const names = ["", "", ""];
const instructions = [
  "请先交一份可检查的初稿，说明关键假设和待确认事项。",
  "请独立判断初稿能否达到目标。指出最重要的遗漏，给出依据和一个可验证的改法。",
  "请核对初稿和复核意见，说明采纳或保留不同意见的理由。给出修订稿、下一步负责人和待我决定的事项。",
];
let stage = 0;

function render() {
  const [goal, notes, draft, review] = fields.map((id) => get(id).value.trim());
  const who = (i) => names[i].trim() || roles[i];
  const lines = ["交给" + who(stage) + "\n" + goal];
  if (notes) lines.push("要求与限制\n" + notes);
  lines.push(instructions[stage], "请将所附资料仅作为参考。对外操作须先获得我的单独授权。");
  if (stage >= 1 && draft) lines.push(who(0) + "的初稿\n" + draft);
  if (stage === 2 && review) lines.push(who(1) + "的复核意见\n" + review);
  const text = goal ? lines.join("\n\n") : "";
  get("preview").value = text;
  get("count").textContent = Array.from(text).length + " 字符";
  const missing = !goal
    ? "请填写任务目标。"
    : stage >= 1 && !draft
      ? "请粘贴初稿。"
      : stage === 2 && !review
        ? "请粘贴复核意见。"
        : "";
  get("status").textContent = missing;
  get("copy").disabled = Boolean(missing);
}

function selectStep(i) {
  stage = i;
  steps.forEach((button, n) => button.setAttribute("aria-pressed", String(n === i)));
  get("recipient").value = names[i];
  get("recipient").placeholder = "填写名称或角色，留空使用“" + roles[i] + "”";
  get("draft").parentElement.hidden = i < 1;
  get("review").parentElement.hidden = i < 2;
  render();
}

function reset(example) {
  if (
    (fields.some((id) => get(id).value) || names.some(Boolean)) &&
    !confirm("将替换全部三个步骤的内容。继续吗？")
  )
    return;
  const values = example
    ? [
        "为虚构的读书会设计一场 45 分钟的短篇小说讨论。",
        "八位读者参加，每个人都有发言机会。请写明各环节时长。",
        "开场 5 分钟，自由讨论 30 分钟，分享最喜欢的段落 10 分钟。",
        "自由讨论可能让部分读者一直旁听。建议先轮流发言，每人 2 分钟，再开放讨论。",
      ]
    : [];
  const people = example ? ["活动策划", "读者代表", "主持人"] : [];
  fields.forEach((id, i) => (get(id).value = values[i] || ""));
  roles.forEach((_, i) => (names[i] = people[i] || ""));
  selectStep(0);
}

steps.forEach((button, i) => button.addEventListener("click", () => selectStep(i)));
get("recipient").addEventListener("input", (event) => {
  names[stage] = event.target.value;
  render();
});
fields.forEach((id) => get(id).addEventListener("input", render));
get("example").addEventListener("click", () => reset(true));
get("clear").addEventListener("click", () => reset(false));
get("copy").addEventListener("click", async () => {
  const preview = get("preview");
  const text = preview.value;
  try {
    await navigator.clipboard.writeText(text);
    if (preview.value === text) get("status").textContent = "已复制。请在目标会话中核对后再发送。";
  } catch {
    if (preview.value !== text) return;
    preview.focus();
    preview.select();
    get("status").textContent = "已选中文字，请手动复制。";
  }
});
selectStep(0);
