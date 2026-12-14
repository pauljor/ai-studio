"use strict";
const main = document.getElementById("main");
const notice = document.getElementById("notice");
let options = null;
let timer = null;

// Build elements with text nodes only, so project content is never parsed as HTML.
function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (key in node && key !== "list") node[key] = value;
    else node.setAttribute(key, value);
  }
  node.append(...children.flat().filter((c) => c !== null && c !== undefined && c !== false));
  return node;
}

function say(message) {
  notice.textContent = message || "";
  notice.hidden = !message;
}

async function api(path, method = "GET", body) {
  const request = { method, headers: { "X-Studio": "1" } };
  if (body !== undefined) {
    request.body = body instanceof Blob ? body : JSON.stringify(body);
  }
  const response = await fetch(path, request);
  const data = await response.json();
  if (!response.ok) throw new Error([data.error, data.hint].filter(Boolean).join("\n"));
  return data;
}

async function act(work) {
  say("");
  try { await work(); } catch (error) { say(error.message); window.scrollTo(0, 0); }
}

function select(name, values, current, blank) {
  const list = values.map((v) => (typeof v === "string" ? { id: v, label: v } : v));
  const node = el("select", { name },
    blank ? el("option", { value: "" }, blank) : null,
    list.map((v) => el("option", { value: v.id }, v.label)));
  node.value = current ?? "";
  return node;
}

const field = (title, control) => el("label", {}, title, control);
const button = (text, onclick, extra = {}) => el("button", { type: "button", onclick, ...extra }, text);

async function projectsView() {
  const projects = await api("/api/projects");
  main.replaceChildren(
    el("h1", {}, "Projects"),
    projects.length ? "" : el("p", {}, "No projects yet. ", el("a", { href: "#/new" }, "Make one.")),
    ...projects.map((p) => el("div", { className: "card" },
      el("a", { href: `#/project/${p.id}` }, p.topic),
      el("div", { className: "muted" },
        `${p.id} · ${p.created.slice(0, 10)}${p.exported ? " · exported" : ""}${p.running ? " · running" : ""}`))),
  );
}

function newView() {
  const inherit = "from preset or default";
  const dim = (key, title) => field(title, select(key, options.dimensions[key], "", inherit));
  const form = el("form", {},
    field("Topic", el("input", { name: "topic", required: true })),
    el("div", { className: "row" }, field("Preset", select("preset", options.presets, "", "none"))),
    el("div", { className: "grid" },
      dim("video_type", "Video type"), dim("visual_style", "Visual style"),
      dim("storytelling", "Storytelling"),
      field("Length (seconds)", el("input", { name: "target_duration", type: "number", min: 5, max: 1800 })),
      field("Aspect ratio", select("aspect_ratio", options.aspect_ratio, "", inherit))),
    el("details", {}, el("summary", {}, "More options"),
      el("div", { className: "grid" },
        dim("structure", "Narrative structure"), dim("pacing", "Pacing"),
        dim("color_grade", "Colour grade"), dim("workflow", "Workflow"),
        field("Resolution", select("resolution", options.resolution, "", inherit)),
        field("Visuals", select("scene_media", options.scene_media, "", inherit)),
        field("Format", select("output_format", options.output_format, "", inherit)),
        field("Voice", el("input", { name: "voice", placeholder: options.defaults.voice })),
        field("Language", el("input", { name: "language", placeholder: options.defaults.language })))),
    el("label", { className: "check" }, el("input", { type: "checkbox", name: "mock" }),
      "Placeholder generators (tests the pipeline; output is marked MOCK)"),
    el("div", { className: "row" }, el("button", { className: "primary" }, "Create project")));
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    act(async () => {
      const data = Object.fromEntries(new FormData(form));
      const settings = {};
      for (const [key, value] of Object.entries(data)) {
        if (value === "" || ["topic", "preset", "mock"].includes(key)) continue;
        settings[key] = key === "target_duration" ? Number(value) : value;
      }
      const created = await api("/api/projects", "POST",
        { topic: data.topic, preset: data.preset, mock: Boolean(data.mock), settings });
      location.hash = `#/project/${created.id}`;
    });
  });
  main.replaceChildren(el("h1", {}, "New video"), form);
}

function settingsForm(project) {
  const s = project.settings;
  const dim = (key, title) => field(title, select(key,
    ["structure", "pacing", "color_grade", "workflow"].includes(key)
      ? [{ id: "auto", label: "auto" }, ...options.dimensions[key]] : options.dimensions[key], s[key]));
  const form = el("form", {},
    el("div", { className: "grid" },
      dim("video_type", "Video type"), dim("visual_style", "Visual style"),
      dim("storytelling", "Storytelling"), dim("structure", "Structure"),
      dim("pacing", "Pacing"), dim("color_grade", "Colour grade"), dim("workflow", "Workflow"),
      field("Aspect ratio", select("aspect_ratio", options.aspect_ratio, s.aspect_ratio)),
      field("Resolution", select("resolution", options.resolution, s.resolution)),
      field("Format", select("output_format", options.output_format, s.output_format)),
      field("Transition", select("transition", ["auto", ...options.transitions], s.transition.type)),
      field("Length (seconds)", el("input", { name: "target_duration", type: "number", value: s.target_duration })),
      field("Voice", el("input", { name: "voice", value: s.voice }))),
    el("label", { className: "check" },
      el("input", { type: "checkbox", name: "burn_in", checked: s.subtitles.burn_in }), "Burn in captions"),
    el("details", {}, el("summary", {}, "All settings (JSON)"),
      el("textarea", { name: "advanced", rows: 16 }, JSON.stringify(s, null, 2))));
  const save = () => act(async () => {
    const data = new FormData(form);
    const text = form.elements.advanced.value;
    let changes;
    if (text !== JSON.stringify(s, null, 2)) {
      changes = JSON.parse(text);
    } else {
      changes = { transition: { type: data.get("transition") }, subtitles: { burn_in: data.has("burn_in") } };
      for (const [key, value] of data) {
        if (!["transition", "burn_in", "advanced"].includes(key)) {
          changes[key] = key === "target_duration" ? Number(value) : value;
        }
      }
    }
    await api(`/api/projects/${project.id}/settings`, "PUT", changes);
    await projectView(project.id);
  });
  const name = el("input", { placeholder: "preset-name" });
  form.append(el("div", { className: "row" }, button("Save settings", save), name,
    button("Save as preset", () => act(async () => {
      await api("/api/presets", "POST", { name: name.value, project: project.id });
      options = await api("/api/options");
      say(`Preset "${name.value}" saved.`);
    }))));
  return form;
}

function sceneEditor(project) {
  const script = structuredClone(project.script);
  const busy = project.running;
  const text = (scene, key, title, rows = 2) => field(title, el("textarea", {
    rows, value: scene[key] ?? "",
    oninput: (e) => { if (e.target.value) scene[key] = e.target.value; else delete scene[key]; },
  }));
  const pick = (scene, key, title, values) => {
    const node = select(key, values, scene[key], "automatic");
    node.addEventListener("change", () => { if (node.value) scene[key] = node.value; else delete scene[key]; });
    return field(title, node);
  };
  const save = () => act(async () => {
    await api(`/api/projects/${project.id}/script`, "PUT", script);
    await projectView(project.id);
  });
  const regenerate = (scene, kind) => act(async () => {
    await api(`/api/projects/${project.id}/regenerate`, "POST", { scene: scene.id, kind });
    await projectView(project.id);
  });
  const cards = script.scenes.map((scene, index) => {
    const id = scene.id || `scene_${String(index + 1).padStart(3, "0")}`;
    scene.id = id;
    const media = project.media[id] || {};
    const picture = !media.visual ? el("p", { className: "muted" }, "No picture yet")
      : /\.(mp4|webm|mov)\?/.test(media.visual)
        ? el("video", { src: media.visual, controls: true, preload: "metadata" })
        : el("img", { src: media.visual, alt: `Picture for ${id}`, loading: "lazy" });
    return el("div", { className: "card scene" },
      el("div", {}, el("strong", {}, `${id}${scene.beat ? ` · ${scene.beat}` : ""}`), picture,
        media.voice ? el("audio", { src: media.voice, controls: true, preload: "none" }) : null,
        el("div", { className: "row" },
          button("New picture", () => regenerate(scene, "visual"), { disabled: busy }),
          button("New voice", () => regenerate(scene, "voice"), { disabled: busy }))),
      el("div", {},
        text(scene, "narration", "Narration", 3),
        scene.dialogue ? el("pre", {}, scene.dialogue.map((d) => `${d.character}: ${d.line}`).join("\n")) : null,
        text(scene, "visual_prompt", "Picture prompt"),
        el("details", {}, el("summary", {}, "Shot design"),
          el("div", { className: "grid" },
            pick(scene, "camera_movement", "Camera movement", options.movements),
            pick(scene, "transition", "Transition out", options.transitions)),
          text(scene, "camera_angle", "Camera angle", 1), text(scene, "lighting", "Lighting", 1),
          text(scene, "mood", "Mood", 1), text(scene, "environment", "Environment", 1),
          text(scene, "overlay_text", "Text on screen", 1),
          text(scene, "asset", "Use this asset instead (asset:name)", 1),
          text(scene, "source_image", "Start from this picture (asset:name)", 1))));
  });
  return el("div", {}, ...cards,
    el("div", { className: "row" },
      button("Save storyboard", save, { className: "primary", disabled: busy })));
}

function outputs(project) {
  if (!project.outputs.length) return null;
  const video = project.outputs.filter((o) => /\.(mp4|webm|mov)$/.test(o.name)).pop();
  return el("section", {}, el("h2", {}, "Result"),
    video ? el("video", { className: "final", src: video.url, controls: true, preload: "metadata" }) : null,
    el("ul", {}, project.outputs.map((o) =>
      el("li", {}, el("a", { href: o.url, download: o.name }, o.name)))));
}

async function projectView(id) {
  clearTimeout(timer);
  const project = await api(`/api/projects/${id}`);
  if (location.hash !== `#/project/${id}`) return;
  const run = (body) => act(async () => {
    await api(`/api/projects/${id}/run`, "POST", body);
    await projectView(id);
  });
  const stage = select("stage", project.stages.map((s) => s.name), "", "a single stage…");
  main.replaceChildren(
    el("h1", {}, project.topic),
    el("p", { className: "muted" }, `${id} · ${Object.values(project.labels).join(" · ")}`),
    el("ul", { className: "stages" }, project.stages.map((s) =>
      el("li", { className: s.status, title: s.error }, `${s.name}: ${s.status}`))),
    el("div", { className: "row" },
      button(project.running ? "Running…" : "Run", () => run({}), { className: "primary", disabled: project.running }),
      stage,
      button("Run stage", () => stage.value && run({ stages: [stage.value], force: true }), { disabled: project.running })),
    project.error ? el("pre", {}, project.error) : "",
    project.log.length ? el("pre", {}, project.log.join("\n")) : "",
    project.qa ? el("p", { className: "muted" },
      `Quality checks ${project.qa.passed ? "passed" : "failed"}. ${[...project.qa.errors, ...project.qa.warnings].join(" ")}`) : "",
    outputs(project) || "",
    el("h2", {}, "Settings"), el("details", {}, el("summary", {}, "Edit configuration"), settingsForm(project)),
    el("h2", {}, "Script and storyboard"),
    project.script_error ? el("pre", {}, project.script_error)
      : project.script ? sceneEditor(project)
        : el("p", {}, "No script yet. Run the project; with the claude-code writer, ask Claude Code to write it."),
  );
  if (project.running) timer = setTimeout(() => act(() => projectView(id)), 1500);
}

async function assetsView() {
  const assets = await api("/api/assets");
  const form = el("form", {},
    el("div", { className: "grid" },
      field("File", el("input", { type: "file", name: "file", required: true })),
      field("Kind", select("kind", options.asset_kinds, "image")),
      field("Name (optional)", el("input", { name: "name" })),
      field("Author", el("input", { name: "author" })),
      field("Licence", el("input", { name: "licence" })),
      field("Source", el("input", { name: "source" }))),
    el("div", { className: "row" }, el("button", { className: "primary" }, "Add asset")));
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    act(async () => {
      const data = new FormData(form);
      const file = data.get("file");
      data.delete("file");
      const query = new URLSearchParams([...data, ["filename", file.name]]);
      await api(`/api/assets?${query}`, "POST", file);
      await assetsView();
    });
  });
  main.replaceChildren(el("h1", {}, "Assets"), form,
    el("div", { className: "grid" }, assets.map((a) => el("div", { className: "card" },
      ["image", "logo", "character", "environment"].includes(a.kind) ? el("img", { src: a.url, alt: a.name }) : null,
      ["audio", "music", "sfx"].includes(a.kind) ? el("audio", { src: a.url, controls: true, preload: "none" }) : null,
      a.kind === "video" ? el("video", { src: a.url, controls: true, preload: "metadata" }) : null,
      el("div", {}, `asset:${a.name} (v${a.version})`),
      el("div", { className: "muted" }, [a.kind, a.licence || "no licence recorded"].join(" · "))))));
}

async function providersView() {
  main.replaceChildren(el("h1", {}, "Providers"), el("p", {}, "Checking…"));
  const providers = await api("/api/providers");
  main.replaceChildren(el("h1", {}, "Providers"),
    ...providers.map((p) => el("div", { className: `card ${p.available ? "done" : "failed"}` },
      `${p.kind}: ${p.name}${p.default ? " (default)" : ""} — ${p.available ? "available" : "unavailable"}`,
      el("div", { className: "muted" }, p.detail))));
}

async function route() {
  clearTimeout(timer);
  say("");
  await act(async () => {
    options = options || await api("/api/options");
    const [, page, id] = location.hash.split("/");
    if (page === "new") newView();
    else if (page === "project") await projectView(id);
    else if (page === "assets") await assetsView();
    else if (page === "providers") await providersView();
    else await projectsView();
  });
}

window.addEventListener("hashchange", route);
route();
