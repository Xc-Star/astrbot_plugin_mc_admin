const bridge = window.AstrBotPluginView;
const $ = (id) => document.getElementById(id);
const state = { projects: 1, materials: 1, locations: 1, logs: 1, project: null };
const requests = {};
const dimensions = { "0": "主世界", "1": "地狱", "2": "末地" };

function node(tag, text, className) {
  const element = document.createElement(tag);
  if (text !== undefined && text !== null) element.textContent = String(text);
  if (className) element.className = className;
  return element;
}

function button(text, action, className) {
  const element = node("button", text, className);
  element.type = "button";
  element.addEventListener("click", () => run(action));
  return element;
}

async function run(action) {
  try {
    $("message").textContent = "";
    $("message").className = "";
    await action();
  } catch (error) {
    $("message").textContent = error instanceof Error ? error.message : String(error);
    $("message").className = "error";
  }
}

function showDetail(title, text) {
  $("detail-title").textContent = title;
  $("detail-content").textContent = text;
  $("detail").showModal();
}

function showForm(title, fields, submit, submitLabel = "保存") {
  const dialog = $("editor");
  const form = $("editor-form");
  const container = $("editor-fields");
  $("editor-title").textContent = title;
  $("editor-error").textContent = "";
  container.replaceChildren();
  const inputs = {};
  for (const field of fields) {
    const label = node("label", field.label);
    let input;
    if (field.options) {
      input = node("select");
      for (const [value, text] of field.options) {
        const option = node("option", text);
        option.value = value;
        input.append(option);
      }
    } else {
      input = node("input");
      input.type = field.type || "text";
      if (field.accept) input.accept = field.accept;
      if (field.type === "number") input.min = "1";
    }
    input.name = field.name;
    input.required = field.required !== false;
    if (field.value !== undefined) input.value = String(field.value);
    label.append(input);
    container.append(label);
    inputs[field.name] = input;
  }
  const submitButton = form.querySelector('button[type="submit"]');
  submitButton.textContent = submitLabel;
  form.onsubmit = async (event) => {
    event.preventDefault();
    $("editor-error").textContent = "";
    submitButton.disabled = true;
    try {
      const values = {};
      for (const field of fields) {
        const input = inputs[field.name];
        values[field.name] = field.type === "file" ? input.files[0] : input.value;
      }
      await submit(values);
      dialog.close();
    } catch (error) {
      $("editor-error").textContent = error instanceof Error ? error.message : String(error);
    } finally {
      submitButton.disabled = false;
    }
  };
  dialog.showModal();
}

function confirmAction(title, description, action) {
  showForm(title, [], action, "确认");
  $("editor-fields").append(node("p", description));
}

function table(container, headers, rows) {
  container.replaceChildren();
  if (!rows.length) {
    container.append(node("p", "暂无数据。"));
    return;
  }
  const wrapper = node("div", undefined, "table-wrap");
  const element = node("table");
  const head = node("thead");
  const header = node("tr");
  headers.forEach((value) => header.append(node("th", value)));
  head.append(header);
  element.append(head);
  const body = node("tbody");
  for (const row of rows) {
    const tr = node("tr");
    for (const value of row) {
      const td = node("td");
      if (value instanceof Node) td.append(value);
      else td.textContent = value === null || value === undefined ? "—" : String(value);
      tr.append(td);
    }
    body.append(tr);
  }
  element.append(body);
  wrapper.append(element);
  container.append(wrapper);
}

function pagination(container, key, total, load) {
  container.replaceChildren();
  const page = state[key];
  const previous = button("上一页", async () => { state[key]--; await load(); });
  previous.disabled = page <= 1;
  const next = button("下一页", async () => { state[key]++; await load(); });
  next.disabled = page * 50 >= total;
  container.append(previous, node("span", `第 ${page} 页，共 ${total} 条`), next);
}

async function fetchLatest(key, endpoint, params) {
  const sequence = (requests[key] || 0) + 1;
  requests[key] = sequence;
  const data = await bridge.apiGet(endpoint, params);
  return requests[key] === sequence ? data : null;
}

const projectFields = (project = null) => [
  { name: "name", label: "工程名称", value: project?.name || "" },
  { name: "dimension", label: "维度", options: [["0", "主世界"], ["1", "地狱"], ["2", "末地"]], value: project?.dimension || "0" },
  { name: "location", label: "坐标（X Y Z）", value: project?.location || "" },
  ...(!project ? [{ name: "file", label: "材料文件（最大 50 MB）", type: "file", accept: ".txt,.csv,.litematic" }] : []),
];

async function loadProjects() {
  const result = await fetchLatest("projects", "projects", { page: state.projects, limit: 50, search: $("project-search").value });
  if (!result) return;
  if (!result.items.length && state.projects > 1 && (state.projects - 1) * 50 >= result.total) {
    state.projects = Math.max(1, Math.ceil(result.total / 50));
    return loadProjects();
  }
  const rows = result.items.map((project) => {
    const actions = node("div", undefined, "actions");
    actions.append(
      button("材料", async () => { state.project = project; state.materials = 1; $("material-section").hidden = false; await loadMaterials(); }),
      button("编辑", () => showForm("编辑工程", projectFields(project), async (values) => {
        await bridge.apiPost("projects", { action: "update", id: project.id, ...values });
        if (state.project?.id === project.id) state.project = { ...project, ...values };
        await loadProjects();
        if (state.project?.id === project.id) await loadMaterials();
      })),
      button("删除", () => confirmAction("删除工程", `删除 ${project.name} 及其全部材料？`, async () => {
        await bridge.apiPost("projects", { action: "delete", id: project.id });
        if (state.project?.id === project.id) { state.project = null; $("material-section").hidden = true; }
        await loadProjects();
      }), "danger"),
    );
    return [project.name, dimensions[project.dimension] || project.dimension, project.location, project.create_user, `${project.completed_count}/${project.material_count}`, actions];
  });
  table($("project-list"), ["工程", "维度", "坐标", "创建者", "已完成材料", "操作"], rows);
  pagination($("project-pagination"), "projects", result.total, loadProjects);
}

async function loadMaterials() {
  if (!state.project) return;
  const id = state.project.id;
  const result = await fetchLatest("materials", `projects/${id}/materials`, {
    page: state.materials, limit: 50, search: $("material-search").value, state: $("material-state").value,
  });
  if (!result || !state.project || state.project.id !== id) return;
  if (!result.items.length && state.materials > 1 && (state.materials - 1) * 50 >= result.total) {
    state.materials = Math.max(1, Math.ceil(result.total / 50));
    return loadMaterials();
  }
  $("material-title").textContent = `${result.project.name} · 材料`;
  const rows = result.items.map((material) => {
    const materialCell = node("div", undefined, "material-name");
    const icon = node("span", "?", "material-icon");
    icon.setAttribute("aria-hidden", "true");
    if (material.image_url) {
      const image = node("img");
      image.alt = "";
      image.loading = "lazy";
      image.referrerPolicy = "no-referrer";
      image.addEventListener("load", () => icon.firstChild.remove(), { once: true });
      image.addEventListener("error", () => image.remove(), { once: true });
      image.src = material.image_url;
      icon.append(image);
    }
    materialCell.append(icon, node("span", material.name || "未知材料"));
    const actions = node("div", undefined, "actions");
    actions.append(
      button("认领", () => showForm("认领材料", [{ name: "recipient", label: "认领人", value: material.recipient || "" }], async (values) => {
        await bridge.apiPost(`projects/${id}/materials`, { action: "claim", id: material.id, ...values });
        await loadMaterials();
      })),
      button("提交", () => showForm("提交材料", [
        { name: "count", label: "数量", type: "number" },
        { name: "unit", label: "单位", options: [["个", "个"], ["组", "组"], ["盒", "盒"]] },
        { name: "location", label: "存放位置或假人" },
      ], async (values) => {
        await bridge.apiPost(`projects/${id}/materials`, { action: "commit", id: material.id, ...values, count: Number(values.count) });
        await Promise.all([loadMaterials(), loadProjects()]);
      })),
    );
    return [material.number, materialCell, material.name_id, `${material.commit_count}/${material.total}`, material.recipient, material.location, actions];
  });
  table($("material-list"), ["编号", "材料", "物品 ID", "进度", "认领人", "位置", "操作"], rows);
  pagination($("material-pagination"), "materials", result.total, loadMaterials);
}

const locationFields = (location = null) => [
  { name: "name", label: "位置名称", value: location?.name || "" },
  { name: "overworld", label: "主世界坐标（X Y Z）", value: location?.overworld || "", required: false },
  { name: "nether", label: "地狱坐标（X Y Z）", value: location?.nether || "", required: false },
  { name: "end", label: "末地坐标（X Y Z）", value: location?.end || "", required: false },
];

async function loadLocations() {
  const result = await fetchLatest("locations", "locations", { page: state.locations, limit: 50, search: $("location-search").value });
  if (!result) return;
  if (!result.items.length && state.locations > 1 && (state.locations - 1) * 50 >= result.total) {
    state.locations = Math.max(1, Math.ceil(result.total / 50));
    return loadLocations();
  }
  const rows = result.items.map((location) => {
    const actions = node("div", undefined, "actions");
    actions.append(
      button("编辑", () => showForm("编辑位置", locationFields(location), async (values) => {
        await bridge.apiPost("locations", { action: "update", id: location.id, ...values });
        await loadLocations();
      })),
      button("删除", () => confirmAction("删除位置", `删除位置 ${location.name}？`, async () => {
        await bridge.apiPost("locations", { action: "delete", id: location.id });
        await loadLocations();
      }), "danger"),
    );
    return [location.name, location.overworld, location.nether, location.end, actions];
  });
  table($("location-list"), ["名称", "主世界", "地狱", "末地", "操作"], rows);
  pagination($("location-pagination"), "locations", result.total, loadLocations);
}

async function loadWhitelist() {
  $("whitelist-status").textContent = "正在查询服务器白名单…";
  const result = await fetchLatest("whitelist", "whitelist", {});
  if (!result) return;
  const status = $("whitelist-status");
  status.replaceChildren();
  // status.append(node("div", result.complete ? "所有服务器查询成功" : `无法确认所有服务器一致：${result.discovery_error || "部分服务器查询失败或没有服务器"}`, `status-banner ${result.complete ? "success" : "incomplete"}`));
  const summary = node("div", undefined, "whitelist-summary");
  for (const [label, value] of [
    ["合并名单", `${result.merged.length} 人`],
    ["成功查询服务器的共同名单", `${result.common.length} 人`],
    ["查询失败的服务器", `${result.servers.filter((server) => server.error).length} 台`],
  ]) {
    const card = node("div", undefined, "summary-card");
    card.append(node("span", label), node("strong", value));
    summary.append(card);
  }
  status.append(summary, node("h3", "服务器查询结果"));
  const common = new Set(result.common);
  const rows = result.servers.map((server) => {
    const badge = node("span", server.error || `${server.players.length} 人`, `status-badge ${server.error ? "incomplete" : "success"}`);
    return [
      server.server,
      badge,
      server.error ? "未知" : server.players.filter((name) => !common.has(name)).join("、") || "无",
    ];
  });
  const serverTable = node("div");
  table(serverTable, ["服务器", "查询结果", "相对共同名单的差异"], rows);
  status.append(serverTable);
  const container = $("whitelist-list");
  const heading = node("div", undefined, "whitelist-list-heading");
  const search = node("input");
  search.type = "search";
  search.placeholder = "搜索玩家或 UUID";
  search.setAttribute("aria-label", "搜索白名单玩家或 UUID");
  heading.append(node("h3", `合并名单 · ${result.merged.length} 人`), search);
  const list = node("div");
  const notice = node("p", result.uuid_error || "UUID 来自本地缓存，未记录或存在冲突时显示为未知，可能与服务器实际 UUID 不同。", result.uuid_error ? "warning" : "empty-players");
  const updatePlayers = () => {
    const term = search.value.trim().toLocaleLowerCase();
    const players = result.merged.filter((name) => name.toLocaleLowerCase().includes(term) || (result.uuids?.[name] || "").toLocaleLowerCase().includes(term));
    table(list, ["玩家", "UUID（本地缓存）"], players.map((name) => [name, result.uuids?.[name] || "未知"]));
  };
  search.addEventListener("input", updatePlayers);
  container.replaceChildren(heading, notice, list);
  updatePlayers();
}

function changeWhitelist(action) {
  showForm(action === "add" ? "新增白名单" : "移除白名单", [{ name: "username", label: "玩家名称" }], async (values) => {
    const result = await bridge.apiPost("whitelist", { action, ...values });
    const lines = result.servers.map((item) => `${item.server}：${item.status}\n${item.reply}`);
    lines.push(`本地缓存：${result.cache_status}`);
    if (result.discovery_error) lines.push(`CCA：${result.discovery_error}`);
    await loadWhitelist();
    setTimeout(() => showDetail("各服务器执行结果", lines.join("\n\n")), 0);
  }, action === "add" ? "添加" : "移除");
}

async function loadLogs() {
  const result = await fetchLatest("logs", "command-logs", {
    page: state.logs, limit: 50, type: $("log-type").value, server: $("log-server").value,
    sender: $("log-sender").value, from: $("log-from").value, to: $("log-to").value,
  });
  if (!result) return;
  const rows = result.items.map((entry) => [
    entry.created_at, entry.command_type, entry.server_name, `${entry.sender_name} (${entry.sender_id})`,
    entry.status, entry.command_preview,
    button("详情", async () => {
      const detail = await bridge.apiGet(`command-logs/${entry.id}`);
      showDetail("命令日志详情", `时间：${detail.created_at}\n平台：${detail.platform}\n群：${detail.group_id}\n操作者：${detail.sender_name} (${detail.sender_id})\n服务器：${detail.server_name}\n状态：${detail.status}\n\n命令：\n${detail.command}\n\n机器人回复：\n${detail.reply ?? "尚无回复"}`);
    }),
  ]);
  table($("log-list"), ["时间（UTC）", "类型", "服务器", "操作者", "状态", "命令", "操作"], rows);
  pagination($("log-pagination"), "logs", result.total, loadLogs);
}

const loaders = { projects: loadProjects, locations: loadLocations, whitelist: loadWhitelist, logs: loadLogs };
for (const tab of document.querySelectorAll("#tabs button")) {
  tab.addEventListener("click", () => run(async () => {
    for (const item of document.querySelectorAll("#tabs button")) item.removeAttribute("aria-current");
    for (const key of Object.keys(loaders)) $(key).hidden = key !== tab.dataset.tab;
    tab.setAttribute("aria-current", "page");
    await loaders[tab.dataset.tab]();
  }));
}
$("editor-cancel").addEventListener("click", () => $("editor").close());
$("detail-close").addEventListener("click", () => $("detail").close());
$("project-search-button").addEventListener("click", () => run(async () => { state.projects = 1; await loadProjects(); }));
$("material-search-button").addEventListener("click", () => run(async () => { state.materials = 1; await loadMaterials(); }));
$("location-search-button").addEventListener("click", () => run(async () => { state.locations = 1; await loadLocations(); }));
$("log-search-button").addEventListener("click", () => run(async () => { state.logs = 1; await loadLogs(); }));
$("project-add").addEventListener("click", () => showForm("新增工程", projectFields(), async (values) => {
  if (values.file.size > 50 * 1024 * 1024) throw new Error("文件超过 50 MB");
  const prepared = await bridge.apiPost("projects", { action: "prepare", name: values.name, dimension: values.dimension, location: values.location });
  await bridge.upload(`projects/import/${prepared.token}`, values.file);
  state.projects = 1;
  await loadProjects();
}, "创建"));
$("material-export").addEventListener("click", () => run(async () => {
  if (state.project) await bridge.download(`projects/${state.project.id}/export`);
}));
$("location-add").addEventListener("click", () => showForm("新增位置", locationFields(), async (values) => {
  await bridge.apiPost("locations", { action: "create", ...values });
  state.locations = 1;
  await loadLocations();
}));
$("whitelist-refresh").addEventListener("click", () => run(loadWhitelist));
$("whitelist-add").addEventListener("click", () => changeWhitelist("add"));
$("whitelist-remove").addEventListener("click", () => changeWhitelist("remove"));

run(async () => {
  if (!bridge) throw new Error("未找到 AstrBot 视图 Bridge");
  await bridge.ready();
  document.querySelector('#tabs button[data-tab="projects"]').click();
});
