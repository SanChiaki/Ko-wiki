const $ = (s) => document.querySelector(s),
  $$ = (s) => Array.from(document.querySelectorAll(s)),
  write = (s, t) => ($(s).textContent = t);
const tools = [
  {
    op: "path-length",
    where: "扇区明细 L2、M2、N2",
    check: "路径相接，单位为 m，分段复算一致。",
    target: "第 2 页的拉远距离与第 5 页的长度核对。",
    reason: "此例只计算 X 到 W 的给定路径。核定单根长度为 38 m，另作材料估算。",
    label: "X → Y → Z → W · 非比例示意",
    title: "32 m",
  },
  {
    op: "mount-view",
    where: "扇区明细 D2 至 G2",
    check: "杆号、面板和射频设备与挂载清单一一对应。",
    target: "第 2 页抱杆布置，图元可单独编辑。",
    reason: "示例只画 S1 扇区的挂载关系。未提供尺寸与朝向，不能作为施工图。",
    label: "P1 · 单扇区挂载示意",
    title: "1 根杆，3 件挂载",
  },
  {
    op: "port-view",
    where: "扇区明细 H2 至 K2",
    check: "校验两端标识、方向、重复占用和漏连。",
    target: "第 2 页天线连接，每条线保留端点与回执。",
    reason: "输入明确给出两对端口。绘图只决定布局。少一条关键连线就会阻断交付。",
    label: "射频端 → 天线端",
    title: "2 对端口",
  },
];
let chosen = 0,
  view = 0;
const svg = (contents, label) =>
  '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 462 200" role="img" aria-label="' +
  label +
  '">' +
  contents +
  "</svg>";
const text = (x, y, v, fill = "#e7f1ff", size = 16, weight = 600) =>
  '<text x="' +
  x +
  '" y="' +
  y +
  '" fill="' +
  fill +
  '" font-size="' +
  size +
  '" font-weight="' +
  weight +
  '" text-anchor="middle">' +
  v +
  "</text>";
const path = (d, c, w = 2, ex = "") =>
  '<path d="' +
  d +
  '" fill="none" stroke="' +
  c +
  '" stroke-width="' +
  w +
  '" stroke-linecap="round" stroke-linejoin="round" ' +
  ex +
  "/>";
const rect = (x, y, w, h, f, c = "#759aba", r = 8) =>
  '<rect x="' +
  x +
  '" y="' +
  y +
  '" width="' +
  w +
  '" height="' +
  h +
  '" fill="' +
  f +
  '" stroke="' +
  c +
  '" stroke-width="1.7" rx="' +
  r +
  '"/>';
const dot = (x, y, c) =>
  '<circle cx="' + x + '" cy="' + y + '" r="6" fill="#112c47" stroke="' + c + '" stroke-width="3"/>';
const green = "#62edd1",
  light = "#a5cfff",
  warm = "#ffcb82";
function route(missing) {
  const pts = [
      [25, 144],
      [148, 144],
      [148, 56],
      [432, 56],
    ],
    labels = ["X", "Y", "Z", "W"];
  let a = path("M25 170H432 M25 30V170 M432 31V170", "#486783", 1, 'stroke-dasharray="3 7"');
  a += path("M25 144H148V56", "#426989", 6) + path("M25 144H148V56", green, 2.7, 'class="wire"');
  a += missing
    ? path("M148 56H432", warm, 2.7, 'stroke-dasharray="4 8"')
    : path("M148 56H432", "#426989", 6) + path("M148 56H432", green, 2.7, 'class="wire"');
  a +=
    text(86, 125, "12.5 m", light, 18) +
    text(186, 91, "16 m", light, 18) +
    text(290, 37, missing ? "缺少末段" : "3.5 m", missing ? warm : light, 18);
  a +=
    rect(215, 101, 196, 53, "#183b5b", missing ? warm : "#397d86", 9) +
    text(313, 135, missing ? "全长待核" : "合计 32 m", missing ? warm : green, 22, 650);
  pts.forEach(([x, y], i) => {
    let c = i === 3 && missing ? warm : green;
    a +=
      dot(x, y, c) +
      text(x + (i === 1 ? 16 : 0), y + (i === 2 || i === 3 ? -15 : 26), labels[i], "#f2f7ff", 17);
  });
  return svg(
    a,
    missing
      ? "X 至 Y 12.5 m，Y 至 Z 16 m，最后一段待核"
      : "给定路径共 32 米。X 至 Y 12.5 米，Y 至 Z 16 米，Z 至 W 3.5 米。",
  );
}
function mount() {
  let a =
    rect(192, 15, 29, 170, "#376185", "#81afd2", 5) +
    path("M196 22V177", "#9ec9e1", 2) +
    text(207, 13, "P1", green, 14);
  a +=
    rect(65, 35, 64, 126, "#105c67", green, 8) +
    text(97, 91, "天线", "#e2fffa", 18) +
    text(97, 119, "A1", green, 18);
  a +=
    path("M129 98H191 M221 98L312 53 M221 98L312 146", "#8ebfe5", 3) +
    path("M129 98H191 M221 98L312 53 M221 98L312 146", green, 2, 'class="wire"');
  a += dot(191, 98, green) + dot(221, 98, green);
  for (let i = 0; i < 2; i++) {
    let y = 21 + i * 92;
    a +=
      rect(312, y, 108, 64, "#1e4569", "#93bde7") +
      text(366, y + 25, "射频单元", light, 15) +
      text(366, y + 48, "R" + (i + 1), "white", 18);
  }
  return svg(a, "P1 挂载天线 A1 及射频单元 R1 与 R2。");
}
function ports() {
  let a = "";
  for (let i = 0; i < 2; i++) {
    let y = 20 + i * 90,
      n = i + 1;
    a +=
      rect(14, y, 138, 67, "#20496d", light, 9) +
      text(83, y + 25, "射频端", light, 15) +
      text(83, y + 49, "R" + n + "/1", "white", 20) +
      rect(313, y, 136, 67, "#105763", green, 9) +
      text(381, y + 25, "天线端", green, 15) +
      text(381, y + 49, "A1/" + n, "white", 20);
    a +=
      path("M154 " + (y + 34) + "H307", "#426989", 6) +
      path("M154 " + (y + 34) + "H302", green, 2, 'class="wire"') +
      path("M299 " + (y + 26) + "l10 8-10 8", green, 3) +
      text(231, y + 21, "连线 0" + n, "#b2cee8", 14);
  }
  return svg(a, "两条连线。R1 的 1 端口连到 A1 的 1 端口，R2 的 1 端口连到 A1 的 2 端口。");
}
function page(n) {
  view = n;
  $("#examplepage").src = pages[n];
  $("#big").src = pages[n];
  $("#examplepage").alt = [
    "T01、T02 典型场景的抱杆、接线、拉远距离和处置",
    "缺少路径和许可的 T04，保留独立待核",
    "四站路径分段及材料估算复核",
  ][n];
  $$(".figctrl button").forEach((b, i) => b.setAttribute("aria-pressed", i === n));
}
function update() {
  let code = $("#mode").value,
    short = code === "short",
    missing = short && chosen === 0,
    old = code === "revision",
    t = tools[chosen],
    r = data[short ? "T04" : "T01"];
  $$(".tools button").forEach((b, i) => b.setAttribute("aria-pressed", i === chosen));
  write("#scope", r.scope.site + " / S1 / " + (old ? "V1 → V2" : "V1"));
  write(
    "#tag",
    old
      ? "旧结果失效"
      : missing
        ? "缺依据"
        : short
          ? "局部可用"
          : chosen === 0
            ? "已复核分段"
            : "已复核图元",
  );
  $("#tag").classList.toggle("warn", missing || old);
  $("#art").innerHTML = chosen === 0 ? route(missing) : chosen === 1 ? mount() : ports();
  $("#art").style.opacity = old ? ".48" : "1";
  write("#artlabel", (old ? "旧稿  /  " : "") + t.label);
  write("#op", "engineering." + t.op + "@1.0.0");
  write("#result", old ? "等待新版本" : missing ? "距离待核" : t.title);
  write(
    "#reason",
    old
      ? "此处模拟版次变化。V1 的预览仅供历史追溯，必须核对 V2 的输入，再为新版本生成回执。"
      : missing
        ? "T04 的 Z 到 W 为空。前两段的和不能作为全程，禁止用 0 补齐。抱杆和连接图仍可核对。"
        : short
          ? "最后一段长度缺失不影响已明确的图元关系。可先查看图纸，整组方案仍待核。"
          : t.reason,
  );
  write("#where", (short ? t.where.replaceAll("2", "5") : t.where) + (old ? "（旧）" : ""));
  write(
    "#check",
    old
      ? "复核设计版次、输入摘要和被批准的图纸版本。"
      : missing
        ? "最后一段缺少有效值，计算在调用前被拦截。"
        : t.check,
  );
  write(
    "#outcome",
    old
      ? "重新生成预览与审核，旧图不可直接采用。"
      : missing
        ? "第 4、5 页显示待核，暂停整组采用。"
        : short
          ? "第 4 页只显示当前可证实的关系。"
          : t.target,
  );
  write("#adopt", old || short ? "暂缓采用" : "复核采用");
  let num = document.createElement("b");
  num.textContent = "05";
  $("#adopt").prepend(num);
  let proof = $("#proof");
  proof.replaceChildren();
  let link = document.createElement("a");
  link.href = "合成演练/receipts/" + r.sha + ".json";
  link.textContent = "完整回执文件 ↗";
  link.setAttribute("target", "_blank");
  link.rel = "noreferrer";
  proof.append(
    (old ? "模拟换版，下面展示原始 V1 回执。" : "来自本次离线演练。") +
      "回执摘要 " +
      r.sha.slice(0, 12) +
      "…",
    link,
  );
  let pre = document.createElement("pre");
  pre.textContent = JSON.stringify(
    r.calls[t.op] || { scope: r.scope, blocked: r.blocked[t.op], result: null },
    null,
    2,
  );
  proof.append(pre);
  page(short ? 1 : 0);
}
$$("[data-t]").forEach(
  (b, n) =>
    (b.onclick = () => {
      chosen = n;
      update();
    }),
);
$$("[data-page]").forEach((b, i) => (b.onclick = () => page(i)));
$("#mode").onchange = update;
$("#receipt").onclick = () => {
  let b = $("#receipt"),
    p = $("#proof");
  p.hidden = !p.hidden;
  b.setAttribute("aria-expanded", !p.hidden);
  b.innerHTML = p.hidden ? "查看调用回执 <b>＋</b>" : "收起调用回执 <b>−</b>";
};
$("#print").onclick = () => window.print();
$("#zoom").onclick = () => $("#dialog").showModal();
$("#close").onclick = () => $("#dialog").close();
$("#dialog").onclick = (e) => {
  if (e.target === $("#dialog")) $("#dialog").close();
};
function menu(v) {
  $("#nav").classList.toggle("open", v);
  $("#openmenu").setAttribute("aria-expanded", v);
}
$("#openmenu").onclick = () => menu(!$("#nav").classList.contains("open"));
document.addEventListener("click", (e) => {
  if (!e.target.closest("#openmenu") && (!e.target.closest("#nav") || e.target.closest("a"))) menu(false);
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") menu(false);
});
const anchors = $$("a[data-nav]");
function active() {
  let index = 0;
  anchors.forEach((a, i) => {
    if (document.getElementById(a.dataset.nav).getBoundingClientRect().top < 132) index = i;
  });
  if (window.innerHeight + window.scrollY >= document.body.scrollHeight - 5) index = anchors.length - 1;
  anchors.forEach((a, i) => {
    a.classList.toggle("on", i === index);
    if (i === index) a.setAttribute("aria-current", "location");
    else a.removeAttribute("aria-current");
  });
}
addEventListener("scroll", active, { passive: true });
addEventListener("resize", active);
$$("button.copy").forEach((b) => {
  b.onclick = async () => {
    let code = b.closest(".codewrap").querySelector("code");
    try {
      await navigator.clipboard.writeText(code.textContent);
      b.textContent = "已复制";
    } catch (e) {
      let sel = window.getSelection(),
        range = document.createRange();
      range.selectNodeContents(code);
      sel.removeAllRanges();
      sel.addRange(range);
      b.textContent = document.execCommand("copy") ? "已复制" : "已选中，请复制";
    }
    setTimeout(() => (b.textContent = "复制"), 1800);
  };
});
update();
active();
