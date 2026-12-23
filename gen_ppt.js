// Translator Platform Presentation (Enhanced)
const pptxgen = require("pptxgenjs");
const pres = new pptxgen();
pres.layout = "LAYOUT_16x9";
pres.author = "Zhang Gaoming";
pres.title = "Translator 智能翻译平台";

const C = {
  teal: "028090", seafoam: "00A896", mint: "02C39A",
  dark: "1E293B", white: "FFFFFF", light: "F0FDFA",
  mid: "CCFBF1", gray: "64748B", accent: "0D9488",
  muted: "5EEAD4", navy: "0F172A", warm: "F59E0B",
};

const mkShadow = () => ({ type: "outer", color: "000000", blur: 4, offset: 2, angle: 135, opacity: 0.08 });
const mkShadowLg = () => ({ type: "outer", color: "000000", blur: 8, offset: 3, angle: 135, opacity: 0.12 });

function titleBar(slide, title, subtitle) {
  slide.addShape(pres.shapes.RECTANGLE, { x: 0, y: 0, w: 10, h: 0.05, fill: { color: C.teal } });
  slide.addText(title, { x: 0.6, y: 0.2, w: 8.8, h: 0.5, fontSize: 26, fontFace: "Arial", bold: true, color: C.dark, margin: 0 });
  if (subtitle) slide.addText(subtitle, { x: 0.6, y: 0.7, w: 8.8, h: 0.25, fontSize: 11, fontFace: "Arial", color: C.gray, margin: 0 });
  slide.addShape(pres.shapes.LINE, { x: 0.6, y: 1.05, w: 8.8, h: 0, line: { color: C.mid, width: 1 } });
}

function card(slide, x, y, w, h, icon, title, desc, accent) {
  slide.addShape(pres.shapes.RECTANGLE, { x, y, w, h, fill: { color: C.white }, shadow: mkShadow() });
  slide.addShape(pres.shapes.RECTANGLE, { x, y, w, h: 0.05, fill: { color: accent || C.teal } });
  slide.addText(icon, { x: x + 0.12, y: y + 0.15, w: 0.35, h: 0.35, fontSize: 20, align: "center", margin: 0 });
  slide.addText(title, { x: x + 0.12, y: y + 0.52, w: w - 0.24, h: 0.28, fontSize: 12, fontFace: "Arial", bold: true, color: C.dark, margin: 0 });
  slide.addText(desc, { x: x + 0.12, y: y + 0.82, w: w - 0.24, h: h - 0.9, fontSize: 9, fontFace: "Arial", color: C.gray, margin: 0, valign: "top" });
}

function bulletList(slide, x, y, w, h, items) {
  const arr = [];
  items.forEach((item, i) => {
    arr.push({ text: item, options: { bullet: true, breakLine: i < items.length - 1, fontSize: 11, color: C.dark } });
  });
  slide.addText(arr, { x, y, w, h, valign: "top", margin: 0 });
}

// ═══ SLIDE 1: 封面 ═══
(function(){
  let s = pres.addSlide(); s.background = { color: C.teal };
  s.addShape(pres.shapes.RECTANGLE, { x: 0, y: 0, w: 10, h: 5.625, fill: { color: C.navy, transparency: 35 } });
  s.addShape(pres.shapes.OVAL, { x: 7.5, y: -1, w: 4.5, h: 4.5, fill: { color: C.seafoam, transparency: 75 } });
  s.addShape(pres.shapes.OVAL, { x: -2, y: 3.5, w: 4, h: 4, fill: { color: C.mint, transparency: 70 } });
  s.addText("Translator", { x: 1, y: 1.1, w: 8, h: 1, fontSize: 48, fontFace: "Arial", bold: true, color: C.white, margin: 0 });
  s.addText("AI 智能翻译平台", { x: 1, y: 2.1, w: 8, h: 0.7, fontSize: 30, fontFace: "Arial", color: C.muted, margin: 0 });
  s.addShape(pres.shapes.RECTANGLE, { x: 1, y: 3.0, w: 2, h: 0.04, fill: { color: C.mint } });
  s.addText("基于大语言模型的企业级多语言翻译解决方案", { x: 1, y: 3.2, w: 8, h: 0.4, fontSize: 14, fontFace: "Arial", color: C.mid, margin: 0 });
  s.addText("Organization: zhanggaoming  |  v2.0.0  |  2026", { x: 1, y: 4.6, w: 8, h: 0.3, fontSize: 10, fontFace: "Arial", color: C.gray, margin: 0 });
})();

// ═══ SLIDE 2: 目录 ═══
(function(){
  let s = pres.addSlide(); s.background = { color: C.white };
  titleBar(s, "目录", "CONTENTS");
  const toc = [
    ["01", "项目背景与痛点", "为什么需要智能翻译平台"],
    ["02", "产品定位与亮点", "核心优势与差异化"],
    ["03", "系统架构", "整体技术架构设计"],
    ["04", "文本翻译", "实时 AI 文本翻译能力"],
    ["05", "文档翻译", "多格式文档智能翻译"],
    ["06", "翻译记忆库与术语管理", "一致性保障体系"],
    ["07", "管理后台与监控", "全链路可观测性"],
    ["08", "部署方案", "在线 / 离线一键部署"],
    ["09", "技术栈与安全", "技术选型与安全保障"],
  ];
  toc.forEach((t, i) => {
    const yy = 1.4 + i * 0.45;
    s.addShape(pres.shapes.RECTANGLE, { x: 0.6, y: yy, w: 0.55, h: 0.35, fill: { color: C.teal } });
    s.addText(t[0], { x: 0.6, y: yy, w: 0.55, h: 0.35, fontSize: 14, fontFace: "Arial", bold: true, color: C.white, align: "center", valign: "middle", margin: 0 });
    s.addText(t[1], { x: 1.3, y: yy, w: 3.5, h: 0.35, fontSize: 13, fontFace: "Arial", bold: true, color: C.dark, margin: 0, valign: "middle" });
    s.addText(t[2], { x: 4.8, y: yy, w: 4.5, h: 0.35, fontSize: 10, fontFace: "Arial", color: C.gray, margin: 0, valign: "middle" });
  });
})();

// ═══ SLIDE 3: 项目背景与痛点 ═══
(function(){
  let s = pres.addSlide(); s.background = { color: C.light };
  titleBar(s, "项目背景与痛点", "WHY TRANSLATOR?");
  
  card(s, 0.6, 1.4, 2.8, 2.0, "🔒", "数据安全风险", "使用公有云翻译服务（Google/DeepL）需上传数据至第三方服务器，涉密文档无法使用", C.teal);
  card(s, 3.65, 1.4, 2.8, 2.0, "💰", "高昂 API 成本", "商业翻译 API 按字符计费，大批量文档翻译成本高，长期使用不经济", C.seafoam);
  card(s, 6.7, 1.4, 2.8, 2.0, "📝", "术语不一致", "通用翻译引擎不了解行业术语，专业文档翻译质量差、前后不一致", C.accent);
  
  card(s, 0.6, 3.7, 2.8, 1.5, "📄", "格式丢失", "在线翻译工具不支持 Word/Excel/PPT 格式，排版完全丢失需人工恢复", "0891B2");
  card(s, 3.65, 3.7, 2.8, 1.5, "🌐", "网络依赖", "内网/隔离环境无法访问公有云，军工、金融等行业完全不可用", C.warm);
  card(s, 6.7, 3.7, 2.8, 1.5, "⚡", "并发瓶颈", "多人同时翻译时 API 限流，影响工作效率", C.teal);
})();

// ═══ SLIDE 4: 产品定位 ═══
(function(){
  let s = pres.addSlide(); s.background = { color: C.white };
  titleBar(s, "产品定位与核心亮点", "PRODUCT HIGHLIGHTS");
  
  const highlights = [
    ["🏠", "完全本地部署", "数据 100% 留在企业内网，无需互联网连接，满足合规要求"],
    ["🧠", "大模型驱动", "27B 参数大语言模型，翻译质量接近人工水平"],
    ["📚", "术语+记忆库", "自动学习企业术语和翻译习惯，越用越准"],
    ["📄", "4 种文档格式", "Word / Excel / PPT / PDF 原文排版完美保留"],
    ["⚡", "CPU 即可运行", "无需 GPU 也能部署，降低硬件成本"],
    ["📦", "离线安装包", "一键下载全量依赖，U盘拷贝到内网即装即用"],
    ["📊", "全链路监控", "CPU / 内存 / 引擎 / 请求量实时图表"],
    ["🔧", "动态并发控制", "Web 界面实时调整翻译并发数和速率限制"],
  ];
  highlights.forEach((h, i) => {
    const row = Math.floor(i / 2), col = i % 2;
    const xx = 0.6 + col * 4.55, yy = 1.35 + row * 1.0;
    s.addShape(pres.shapes.RECTANGLE, { x: xx, y: yy, w: 4.2, h: 0.85, fill: { color: C.light }, shadow: mkShadow() });
    s.addShape(pres.shapes.RECTANGLE, { x: xx, y: yy, w: 0.06, h: 0.85, fill: { color: row % 2 === 0 ? C.teal : C.seafoam } });
    s.addText(h[0], { x: xx + 0.15, y: yy + 0.05, w: 0.4, h: 0.3, fontSize: 18, margin: 0 });
    s.addText(h[1], { x: xx + 0.6, y: yy + 0.05, w: 3.4, h: 0.25, fontSize: 12, bold: true, color: C.dark, margin: 0 });
    s.addText(h[2], { x: xx + 0.6, y: yy + 0.35, w: 3.4, h: 0.4, fontSize: 9, color: C.gray, margin: 0, valign: "top" });
  });
})();

// ═══ SLIDE 5: 系统架构 ═══
(function(){
  let s = pres.addSlide(); s.background = { color: C.light };
  titleBar(s, "系统架构", "SYSTEM ARCHITECTURE");
  
  const layers = [
    ["用户浏览器", "Chrome / Edge / Firefox", C.teal],
    ["Nginx 反向代理", "静态资源 + API 代理 + 负载均衡", C.seafoam],
    ["FastAPI 后端", "REST API + JWT 认证 + WebSocket 推送", "0D9488"],
    ["Celery Worker", "异步翻译任务队列 + 文档处理", "14B8A6"],
    ["Redis", "缓存 + 会话 + 速率限制 + WebSocket 状态", "2DD4BF"],
    ["MinIO", "对象存储（文档上传/下载）", "5EEAD4"],
    ["Ollama / vLLM", "LLM 推理引擎（CPU/GPU）", "99F6E4"],
  ];
  layers.forEach((l, i) => {
    const y = 1.35 + i * 0.55;
    s.addShape(pres.shapes.RECTANGLE, { x: 0.6, y, w: 5.5, h: 0.45, fill: { color: l[2] }, shadow: mkShadow() });
    s.addText(l[0], { x: 0.75, y, w: 2.5, h: 0.45, fontSize: 11, bold: true, color: i >= 5 ? C.dark : C.white, margin: 0, valign: "middle" });
    s.addText(l[1], { x: 3.3, y, w: 2.7, h: 0.45, fontSize: 9, color: i >= 5 ? C.gray : "E2E8F0", margin: 0, valign: "middle" });
  });
  
  // Right side: connection arrows
  layers.forEach((_, i) => {
    if (i < 6) {
      const y1 = 1.35 + i * 0.55 + 0.45, y2 = 1.35 + (i + 1) * 0.55;
      const mx = 3.35;
      s.addShape(pres.shapes.LINE, { x: mx, y: y1, w: 0, h: y2 - y1 - 0.45, line: { color: "CBD5E1", width: 1.5, dashType: "dash" } });
    }
  });
  
  card(s, 6.5, 1.35, 3.1, 1.2, "🔐", "安全认证", "JWT Token + bcrypt\n密码哈希 + 角色鉴权", C.teal);
  card(s, 6.5, 2.75, 3.1, 1.2, "📡", "实时推送", "WebSocket 进度推送\n翻译进度实时展示", C.seafoam);
  card(s, 6.5, 4.15, 3.1, 1.1, "🔀", "引擎切换", "Ollama ⇄ vLLM\n一键切换推理后端", C.accent);
})();

// ═══ SLIDE 6: 文本翻译 ═══
(function(){
  let s = pres.addSlide(); s.background = { color: C.white };
  titleBar(s, "文本翻译", "TEXT TRANSLATION");
  
  s.addText("翻译流程", { x: 0.6, y: 1.3, w: 8.8, h: 0.3, fontSize: 14, bold: true, color: C.dark, margin: 0 });
  const flow = ["输入文本", "术语替换", "记忆库查询", "AI 翻译", "质量校验", "输出结果"];
  flow.forEach((f, i) => {
    const xx = 0.6 + i * 1.55;
    s.addShape(pres.shapes.OVAL, { x: xx + 0.3, y: 1.7, w: 0.7, h: 0.7, fill: { color: C.teal } });
    s.addText(String(i+1), { x: xx + 0.3, y: 1.7, w: 0.7, h: 0.7, fontSize: 18, bold: true, color: C.white, align: "center", valign: "middle", margin: 0 });
    if (i < 5) s.addShape(pres.shapes.LINE, { x: xx + 1.05, y: 2.05, w: 0.45, h: 0, line: { color: C.mid, width: 2 } });
    s.addText(f, { x: xx, y: 2.55, w: 1.4, h: 0.3, fontSize: 10, bold: true, color: C.dark, align: "center", margin: 0 });
  });
  
  // Feature details
  s.addText("功能详情", { x: 0.6, y: 3.1, w: 8.8, h: 0.3, fontSize: 14, bold: true, color: C.dark, margin: 0 });
  card(s, 0.6, 3.5, 2.8, 1.8, "🌍", "多语言支持", "自动检测源语言，支持常见语种互译\n中文/英文/日文/韩文/法文/德文...", C.teal);
  card(s, 3.65, 3.5, 2.8, 1.8, "✂️", "智能分段", "自动拆分长文本为合适段落\n保留上下文重叠，避免语义断裂", C.seafoam);
  card(s, 6.7, 3.5, 2.8, 1.8, "✅", "质量校验", "占位符/HTML标签/数字/Markdown\n自动校验翻译完整性", C.accent);
})();

// ═══ SLIDE 7: 文档翻译 ═══
(function(){
  let s = pres.addSlide(); s.background = { color: C.light };
  titleBar(s, "文档翻译", "DOCUMENT TRANSLATION");
  
  const fmts = [
    ["📝", "Word .docx", "段落/表格/样式完整保留", "2B579A"],
    ["📊", "Excel .xlsx", "多 Sheet 支持\n单元格内容逐个翻译", "217346"],
    ["📽️", "PPT .pptx", "文本框/占位符/备注\n全部翻译并保留布局", "D24726"],
    ["📕", "PDF", "文本抽取 + 翻译\n还原为可读译文", "E74C3C"],
  ];
  fmts.forEach((f, i) => {
    const xx = 0.6 + i * 2.35;
    s.addShape(pres.shapes.RECTANGLE, { x: xx, y: 1.35, w: 2.1, h: 2.0, fill: { color: C.white }, shadow: mkShadow() });
    s.addShape(pres.shapes.RECTANGLE, { x: xx, y: 1.35, w: 2.1, h: 0.06, fill: { color: f[3] } });
    s.addText(f[0], { x: xx, y: 1.55, w: 2.1, h: 0.5, fontSize: 30, align: "center", margin: 0 });
    s.addText(f[1], { x: xx + 0.1, y: 2.1, w: 1.9, h: 0.3, fontSize: 12, bold: true, color: C.dark, align: "center", margin: 0 });
    s.addText(f[2], { x: xx + 0.1, y: 2.4, w: 1.9, h: 0.8, fontSize: 9, color: C.gray, align: "center", valign: "top", margin: 0 });
  });
  
  s.addText("处理流程", { x: 0.6, y: 3.6, w: 8.8, h: 0.25, fontSize: 13, bold: true, color: C.dark, margin: 0 });
  const steps = ["上传文档", "格式解析\n提取文本结构", "术语替换\n匹配术语库", "分批翻译\nAI 引擎处理", "质量校验\n完整性检查", "重组文档\n保留原排版", "下载译文"];
  steps.forEach((st, i) => {
    const xx = 0.6 + i * 1.3;
    s.addShape(pres.shapes.RECTANGLE, { x: xx, y: 4.0, w: 1.1, h: 1.2, fill: { color: i % 2 ? C.seafoam : C.teal }, shadow: mkShadow() });
    s.addText(st, { x: xx + 0.05, y: 4.05, w: 1.0, h: 1.1, fontSize: 8, color: C.white, align: "center", valign: "middle", margin: 0 });
    if (i < 6) s.addText("→", { x: xx + 1.05, y: 4.4, w: 0.3, h: 0.4, fontSize: 14, bold: true, color: C.gray, align: "center", margin: 0 });
  });
})();

// ═══ SLIDE 8: 翻译记忆库与术语管理 ═══
(function(){
  let s = pres.addSlide(); s.background = { color: C.white };
  titleBar(s, "翻译记忆库与术语管理", "MEMORY & TERMINOLOGY");
  
  // Memory side
  s.addShape(pres.shapes.RECTANGLE, { x: 0.6, y: 1.35, w: 4.2, h: 3.9, fill: { color: C.light }, shadow: mkShadow() });
  s.addShape(pres.shapes.RECTANGLE, { x: 0.6, y: 1.35, w: 4.2, h: 0.06, fill: { color: C.teal } });
  s.addText("🧠 翻译记忆库", { x: 0.75, y: 1.55, w: 3.8, h: 0.3, fontSize: 14, bold: true, color: C.teal, margin: 0 });
  s.addText("Translation Memory", { x: 0.75, y: 1.82, w: 3.8, h: 0.2, fontSize: 9, color: C.gray, margin: 0 });
  bulletList(s, 0.75, 2.15, 3.8, 2.8, [
    "自动存储每次翻译的原文+译文对",
    "基于 Sentence-Transformers 语义相似度匹配",
    "相似度超过阈值（默认 75%）自动复用",
    "支持模糊匹配和精确匹配两种模式",
    "按用户隔离，不同用户的记忆库独立",
    "支持手动增删改查记忆条目",
    "持续学习：翻译越多，命中率越高",
    "大幅减少重复内容的翻译成本",
  ]);
  
  // Terminology side
  s.addShape(pres.shapes.RECTANGLE, { x: 5.2, y: 1.35, w: 4.2, h: 3.9, fill: { color: C.light }, shadow: mkShadow() });
  s.addShape(pres.shapes.RECTANGLE, { x: 5.2, y: 1.35, w: 4.2, h: 0.06, fill: { color: C.seafoam } });
  s.addText("📚 术语管理", { x: 5.35, y: 1.55, w: 3.8, h: 0.3, fontSize: 14, bold: true, color: C.seafoam, margin: 0 });
  s.addText("Terminology Management", { x: 5.35, y: 1.82, w: 3.8, h: 0.2, fontSize: 9, color: C.gray, margin: 0 });
  bulletList(s, 5.35, 2.15, 3.8, 2.8, [
    "自定义术语表，按语言对配置",
    "翻译前自动执行术语替换",
    "支持精确匹配和大小写敏感控制",
    "替换后可验证哪些术语被应用",
    "行业术语统一（法律/医疗/IT...）",
    "术语库独立于记忆库，可分别管理",
    "支持批量导入/导出术语 CSV",
    "替换后不可逆，保证术语 100% 一致",
  ]);
})();

// ═══ SLIDE 9: 管理后台与监控 ═══
(function(){
  let s = pres.addSlide(); s.background = { color: C.light };
  titleBar(s, "管理后台与全链路监控", "ADMIN & MONITORING");
  
  card(s, 0.6, 1.35, 2.8, 1.6, "📊", "监控仪表盘", "系统健康总览\n服务状态 / 在线用户 / 告警", C.teal);
  card(s, 3.65, 1.35, 2.8, 1.6, "🖥️", "宿主机监控", "CPU 使用率 / 内存 / 磁盘\n网络流量实时曲线", C.seafoam);
  card(s, 6.7, 1.35, 2.8, 1.6, "🔧", "引擎监控", "翻译引擎响应时间\n队列长度 / 吞吐量趋势", C.accent);
  
  card(s, 0.6, 3.2, 2.8, 1.6, "🗄️", "Redis 监控", "内存 / 命中率 / 键数量\n连接数实时图表", "0891B2");
  card(s, 3.65, 3.2, 2.8, 1.6, "📦", "MinIO 监控", "存储用量 / 对象数\nBucket 状态", C.mint);
  card(s, 6.7, 3.2, 2.8, 1.6, "📋", "请求统计", "API 调用量 / 成功率\n翻译字数统计 / 趋势", C.teal);
})();

// ═══ SLIDE 10: 用户管理与并发控制 ═══
(function(){
  let s = pres.addSlide(); s.background = { color: C.white };
  titleBar(s, "用户管理与并发控制", "USER MGMT & CONCURRENCY");
  
  // User management
  s.addShape(pres.shapes.RECTANGLE, { x: 0.6, y: 1.35, w: 4.2, h: 3.9, fill: { color: C.light }, shadow: mkShadow() });
  s.addShape(pres.shapes.RECTANGLE, { x: 0.6, y: 1.35, w: 4.2, h: 0.06, fill: { color: C.teal } });
  s.addText("👥 用户与权限管理", { x: 0.75, y: 1.5, w: 3.8, h: 0.3, fontSize: 14, bold: true, color: C.teal, margin: 0 });
  bulletList(s, 0.75, 1.95, 3.8, 3.0, [
    "管理员 / 普通用户双角色体系",
    "管理员：全局配置、用户管理、系统监控",
    "普通用户：翻译使用、个人记忆库、密码修改",
    "JWT Token 认证，支持过期自动刷新",
    "bcrypt 密码哈希，不存明文",
    "Token 版本控制，支持全量登出",
    "用户数据隔离：记忆库/术语/翻译历史",
    "操作日志审计：登录/翻译/管理操作留痕",
    "登录失败次数限制，防止暴力破解",
  ]);
  
  // Concurrency control
  s.addShape(pres.shapes.RECTANGLE, { x: 5.2, y: 1.35, w: 4.2, h: 3.9, fill: { color: C.light }, shadow: mkShadow() });
  s.addShape(pres.shapes.RECTANGLE, { x: 5.2, y: 1.35, w: 4.2, h: 0.06, fill: { color: C.warm } });
  s.addText("⚙️ 并发与速率控制", { x: 5.35, y: 1.5, w: 3.8, h: 0.3, fontSize: 14, bold: true, color: C.warm, margin: 0 });
  bulletList(s, 5.35, 1.95, 3.8, 3.0, [
    "Web 界面动态调整翻译并发数（1-10）",
    "速率限制：防止单个用户过度占用资源",
    "Redis + 文件双写持久化配置",
    "重启/重新部署后配置不丢失",
    "Celery Worker 数量可弹性扩展",
    "WebSocket 实时推送翻译进度",
    "任务超时控制：大文档 600s 超时",
    "失败重试 + 自动降级策略",
    "适合 10-100 人并发使用场景",
  ]);
})();

// ═══ SLIDE 11: 部署方案 ═══
(function(){
  let s = pres.addSlide(); s.background = { color: C.light };
  titleBar(s, "部署方案", "DEPLOYMENT");
  
  // Online
  s.addShape(pres.shapes.RECTANGLE, { x: 0.6, y: 1.35, w: 4.2, h: 3.9, fill: { color: C.white }, shadow: mkShadow() });
  s.addShape(pres.shapes.RECTANGLE, { x: 0.6, y: 1.35, w: 4.2, h: 0.06, fill: { color: C.teal } });
  s.addText("🌐 在线部署", { x: 0.75, y: 1.5, w: 3.8, h: 0.3, fontSize: 15, bold: true, color: C.teal, margin: 0 });
  s.addText("适用于有外网的服务器环境", { x: 0.75, y: 1.8, w: 3.8, h: 0.2, fontSize: 9, color: C.gray, margin: 0 });
  s.addText([
    { text: "1.  ./install.sh", options: { breakLine: true, fontSize: 12, bold: true, color: C.dark } },
    { text: "自动安装 Docker + Compose，配置镜像加速，检测 GPU 环境", options: { breakLine: true, fontSize: 9, color: C.gray } },
    { text: "", options: { breakLine: true, fontSize: 4 } },
    { text: "2.  ./download-model.sh", options: { breakLine: true, fontSize: 12, bold: true, color: C.dark } },
    { text: "拉取 translategemma:27b 或指定模型", options: { breakLine: true, fontSize: 9, color: C.gray } },
    { text: "", options: { breakLine: true, fontSize: 4 } },
    { text: "3.  ./start.sh", options: { breakLine: true, fontSize: 12, bold: true, color: C.dark } },
    { text: "自动构建镜像 → 测速最优 PyPI 源 → 启动所有服务 → 健康检查", options: { breakLine: true, fontSize: 9, color: C.gray } },
    { text: "", options: { breakLine: true, fontSize: 4 } },
    { text: "启动后访问 http://服务器IP:80", options: { fontSize: 10, bold: true, color: C.teal } },
  ], { x: 0.75, y: 2.15, w: 3.8, h: 2.8, valign: "top", margin: 0 });
  
  // Offline
  s.addShape(pres.shapes.RECTANGLE, { x: 5.2, y: 1.35, w: 4.2, h: 3.9, fill: { color: C.white }, shadow: mkShadow() });
  s.addShape(pres.shapes.RECTANGLE, { x: 5.2, y: 1.35, w: 4.2, h: 0.06, fill: { color: C.seafoam } });
  s.addText("📦 离线部署", { x: 5.35, y: 1.5, w: 3.8, h: 0.3, fontSize: 15, bold: true, color: C.seafoam, margin: 0 });
  s.addText("适用于内网隔离环境 / 军工 / 金融", { x: 5.35, y: 1.8, w: 3.8, h: 0.2, fontSize: 9, color: C.gray, margin: 0 });
  s.addText([
    { text: "1.  在外网机执行 ./download-deps.sh", options: { breakLine: true, fontSize: 12, bold: true, color: C.dark } },
    { text: "下载全量依赖：Python Wheels + Docker 镜像 + Node.js 包 (~7GB)", options: { breakLine: true, fontSize: 9, color: C.gray } },
    { text: "", options: { breakLine: true, fontSize: 4 } },
    { text: "2.  拷贝 cache/ 目录到内网目标机", options: { breakLine: true, fontSize: 12, bold: true, color: C.dark } },
    { text: "U盘 / 移动硬盘 / 内网文件服务器", options: { breakLine: true, fontSize: 9, color: C.gray } },
    { text: "", options: { breakLine: true, fontSize: 4 } },
    { text: "3.  在内网机执行 ./install.sh", options: { breakLine: true, fontSize: 12, bold: true, color: C.dark } },
    { text: "安装 Docker，导入离线镜像包", options: { breakLine: true, fontSize: 9, color: C.gray } },
    { text: "", options: { breakLine: true, fontSize: 4 } },
    { text: "4.  ./start-offline.sh", options: { breakLine: true, fontSize: 12, bold: true, color: C.dark } },
    { text: "加载本地镜像 → 构建项目镜像 → 启动服务", options: { breakLine: true, fontSize: 9, color: C.gray } },
    { text: "", options: { breakLine: true, fontSize: 4 } },
    { text: "全程无需外网连接，完全离线运行", options: { fontSize: 10, bold: true, color: C.seafoam } },
  ], { x: 5.35, y: 2.15, w: 3.8, h: 2.8, valign: "top", margin: 0 });
})();

// ═══ SLIDE 12: 安全保障 ═══
(function(){
  let s = pres.addSlide(); s.background = { color: C.white };
  titleBar(s, "安全保障", "SECURITY");
  
  card(s, 0.6, 1.35, 2.8, 1.5, "🔐", "认证安全", "JWT + bcrypt 密码哈希\nToken 版本控制防重放", C.teal);
  card(s, 3.65, 1.35, 2.8, 1.5, "🛡️", "数据隔离", "多租户全表 user_id 过滤\n用户数据完全隔离", C.seafoam);
  card(s, 6.7, 1.35, 2.8, 1.5, "🚫", "CORS 防护", "禁用 credentials + *\n严格的跨域访问控制", C.accent);
  
  card(s, 0.6, 3.1, 2.8, 1.5, "📝", "审计日志", "登录/翻译/管理操作\n完整操作留痕可追溯", "0891B2");
  card(s, 3.65, 3.1, 2.8, 1.5, "⏱️", "速率限制", "API 频率限制防滥用\nDDoS 基础防护", C.warm);
  card(s, 6.7, 3.1, 2.8, 1.5, "🔒", "内网部署", "完全本地化，数据不出网\n满足等保/合规要求", C.teal);
})();

// ═══ SLIDE 13: 技术栈 ═══
(function(){
  let s = pres.addSlide(); s.background = { color: C.light };
  titleBar(s, "技术栈", "TECH STACK");
  
  const cats = [
    { name: "前端框架", items: ["Vue 3", "Element Plus", "Vite", "Axios", "Vue Router"], color: C.teal },
    { name: "后端框架", items: ["FastAPI", "Gunicorn", "Uvicorn", "Celery", "Pydantic"], color: C.seafoam },
    { name: "数据存储", items: ["SQLite", "Redis", "MinIO", "S3 兼容"], color: C.accent },
    { name: "AI 引擎", items: ["Ollama", "vLLM", "Gemma 27B", "Qwen 14B", "Sentence-BERT"], color: "0891B2" },
    { name: "文档处理", items: ["python-docx", "openpyxl", "python-pptx", "PyMuPDF", "poppler"], color: C.mint },
    { name: "部署运维", items: ["Docker", "Docker Compose", "Nginx", "Buildx", "systemd"], color: C.warm },
  ];
  
  cats.forEach((cat, i) => {
    const y = 1.35 + i * 0.7;
    s.addShape(pres.shapes.RECTANGLE, { x: 0.6, y, w: 1.8, h: 0.55, fill: { color: cat.color } });
    s.addText(cat.name, { x: 0.6, y, w: 1.8, h: 0.55, fontSize: 11, bold: true, color: C.white, align: "center", valign: "middle", margin: 0 });
    cat.items.forEach((item, j) => {
      const xx = 2.65 + j * 1.45;
      s.addShape(pres.shapes.RECTANGLE, { x: xx, y, w: 1.3, h: 0.55, fill: { color: C.white }, shadow: mkShadow() });
      s.addText(item, { x: xx, y, w: 1.3, h: 0.55, fontSize: 9, color: C.dark, align: "center", valign: "middle", margin: 0 });
    });
  });
})();

// ═══ SLIDE 14: 适用场景 ═══
(function(){
  let s = pres.addSlide(); s.background = { color: C.white };
  titleBar(s, "适用场景", "USE CASES");
  
  card(s, 0.6, 1.35, 2.8, 2.2, "🏭", "制造业", "技术文档/操作手册翻译\n术语统一，格式保留", C.teal);
  card(s, 3.65, 1.35, 2.8, 2.2, "⚖️", "法律行业", "合同/协议隐私翻译\n数据不出企业内网", C.seafoam);
  card(s, 6.7, 1.35, 2.8, 2.2, "🏛️", "政府/军工", "完全离线部署\n满足涉密信息系统要求", C.accent);
  
  card(s, 0.6, 3.85, 2.8, 1.4, "🏥", "医疗行业", "病历/研究报告翻译\n患者数据隐私保护", "0891B2");
  card(s, 3.65, 3.85, 2.8, 1.4, "💻", "IT 企业", "API 文档/用户界面\n术语一致，批量高效", C.warm);
  card(s, 6.7, 3.85, 2.8, 1.4, "🎓", "教育科研", "论文/学术资料翻译\n本地运行不限量", C.teal);
})();

// ═══ SLIDE 15: 感谢 ═══
(function(){
  let s = pres.addSlide(); s.background = { color: C.teal };
  s.addShape(pres.shapes.RECTANGLE, { x: 0, y: 0, w: 10, h: 5.625, fill: { color: C.navy, transparency: 25 } });
  s.addShape(pres.shapes.OVAL, { x: -1.5, y: -1.5, w: 5, h: 5, fill: { color: C.seafoam, transparency: 75 } });
  s.addShape(pres.shapes.OVAL, { x: 7.5, y: 3, w: 5, h: 5, fill: { color: C.mint, transparency: 70 } });
  s.addText("感谢聆听", { x: 1, y: 1.3, w: 8, h: 1, fontSize: 42, fontFace: "Arial", bold: true, color: C.white, align: "center", margin: 0 });
  s.addText("THANK YOU", { x: 1, y: 2.3, w: 8, h: 0.5, fontSize: 16, fontFace: "Arial", color: C.muted, align: "center", margin: 0 });
  s.addShape(pres.shapes.RECTANGLE, { x: 3.8, y: 3.0, w: 2.4, h: 0.04, fill: { color: C.mint } });
  s.addText("Translator v2.0  |  Organization: zhanggaoming", { x: 1, y: 3.3, w: 8, h: 0.3, fontSize: 10, fontFace: "Arial", color: C.gray, align: "center", margin: 0 });
  s.addText("如有问题或需要试用，请联系我们", { x: 1, y: 3.9, w: 8, h: 0.3, fontSize: 13, fontFace: "Arial", color: C.mid, align: "center", margin: 0 });
})();

pres.writeFile({ fileName: "/opt/translatorv1/Translator-翻译平台介绍.pptx" })
  .then(() => console.log("PPT done: /opt/translatorv1/Translator-翻译平台介绍.pptx (15 slides)"))
  .catch(e => console.error(e));
