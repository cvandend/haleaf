/* HALeaf card: scenes, community scenes and loops of one device. */

const css = `
  :host { --hl-gap: 10px; }
  ha-card { padding: 16px; display: grid; gap: 16px; }
  button { font: inherit; color: inherit; background: none; border: 0; padding: 0; cursor: pointer; text-align: start; }
  button:focus-visible, input:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; }
  button:disabled { opacity: .5; cursor: default; }
  .bar { height: 12px; border-radius: 6px; box-shadow: inset 0 0 0 1px rgba(127,127,127,.25); }
  .now { border-radius: 16px; padding: 2px; background: var(--hl-now, var(--divider-color)); }
  .now > div { border-radius: 14px; padding: 16px; background: var(--ha-card-background, var(--card-background-color, #fff)); display: grid; gap: 14px; }
  .row { display: flex; align-items: center; gap: 8px; min-width: 0; }
  .grow { flex: 1; min-width: 0; }
  .title { font-size: 1.35em; font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .sub { color: var(--secondary-text-color); font-size: .85em; }
  h3 { margin: 0; font-size: 1.05em; font-weight: 600; flex: 1; }
  .off .bar, .off input[type=range] { opacity: .35; }
  input[type=range] { width: 100%; margin: 0; accent-color: var(--primary-color); }
  .icon { width: 40px; height: 40px; display: grid; place-items: center; border-radius: 50%; flex: none; }
  .icon:hover { background: rgba(127,127,127,.15); }
  .chips { display: flex; flex-wrap: wrap; gap: 8px; }
  .chip { display: flex; align-items: center; border: 1px solid var(--divider-color); border-radius: 18px; min-height: 36px; }
  .chip > button { min-height: 36px; display: flex; align-items: center; gap: 6px; padding: 0 12px; }
  .chip > button + button { padding: 0 10px 0 4px; color: var(--secondary-text-color); }
  .chip.on { border-color: var(--primary-color); color: var(--primary-color); }
  .chip.on button { color: inherit; }
  .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(145px, 1fr)); gap: var(--hl-gap); }
  .tile { position: relative; border: 1px solid var(--divider-color); border-radius: 14px; }
  .tile.on { border-color: var(--primary-color); box-shadow: 0 0 0 1px var(--primary-color); }
  .tile .main { display: grid; grid-template-columns: minmax(0, 1fr); gap: 10px; width: 100%; padding: 12px; box-sizing: border-box; border-radius: 14px; }
  .tile .name { display: flex; align-items: center; gap: 6px; min-height: 24px; font-weight: 500; }
  .tile .name span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .tile.keep .name { padding-right: 28px; }
  .tile .icon { position: absolute; right: 2px; bottom: 4px; color: var(--secondary-text-color); }
  .num { position: absolute; top: -7px; right: -7px; min-width: 22px; height: 22px; border-radius: 11px; background: var(--primary-color); color: var(--text-primary-color, #fff); font-size: 12px; font-weight: 600; display: grid; place-items: center; }
  .scroll { max-height: 440px; overflow: hidden auto; padding: 8px; margin: -8px; }
  .field { font: inherit; color: var(--primary-text-color); background: var(--secondary-background-color); border: 1px solid var(--divider-color); border-radius: 10px; min-height: 40px; padding: 0 12px; box-sizing: border-box; width: 100%; }
  .field.short { width: 76px; }
  select.field { width: auto; }
  .edit { border: 1px solid var(--primary-color); border-radius: 14px; padding: 14px; display: grid; gap: 12px; }
  .wrap { flex-wrap: wrap; }
  .act { min-height: 40px; padding: 0 16px; border-radius: 20px; font-weight: 500; color: var(--primary-color); }
  .act.fill { background: var(--primary-color); color: var(--text-primary-color, #fff); }
  .act.del { color: var(--error-color); }
  .error { color: var(--error-color); }
  .more { justify-self: center; }
  ha-icon { --mdc-icon-size: 20px; flex: none; }
  [hidden] { display: none !important; }
`;

/* All text goes through textContent: community names come from strangers. */
const h = (tag, props = {}, ...children) => {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value === undefined || value === null || value === false) continue;
    if (key.startsWith("on")) el.addEventListener(key.slice(2), value);
    else if (key === "class") el.className = value;
    else if (key === "style" || key === "value" || key === "checked") {
      if (key === "style") el.style.cssText = value;
      else el[key] = value;
    } else el.setAttribute(key, value === true ? "" : value);
  }
  el.append(...children.flat().filter((c) => c !== null && c !== undefined && c !== false));
  return el;
};
const icon = (name) => h("ha-icon", { icon: name });

const gradient = (palette) => {
  const colors = (palette || []).filter((c) => /^[0-9a-f]{6}$/i.test(c)).map((c) => `#${c}`);
  if (!colors.length) return "";
  return `linear-gradient(90deg, ${colors.length > 1 ? colors.join(", ") : `${colors[0]}, ${colors[0]}`})`;
};
const duration = (s) => (s % 60 ? `${s} s` : s % 3600 ? `${s / 60} min` : `${s / 3600} h`);
const same = (a, b) => (a.key || null) === (b.key || null) && a.name === b.name;

class HALeafCard extends HTMLElement {
  static getConfigForm() {
    return {
      schema: [
        { name: "entity", required: true, selector: { entity: { filter: { integration: "haleaf", domain: "select" } } } },
        { name: "community", default: true, selector: { boolean: {} } },
      ],
      computeLabel: (field) => ({ entity: "Scene entity", community: "Community scenes" })[field.name],
    };
  }

  static getStubConfig(hass) {
    const found = Object.values(hass.entities || {}).find(
      (e) => e.platform === "haleaf" && e.translation_key === "scene",
    );
    return { entity: found ? found.entity_id : "" };
  }

  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._query = "";
    this._found = [];
    this._page = 0;
    this._more = false;
    this._loading = false;
    this._search = 0;
    this._edit = null;
    this._error = "";
    this._preview = null;
  }

  setConfig(config) {
    if (!config.entity) throw new Error("Select the HALeaf scene entity");
    this._config = { community: true, ...config };
    this._signature = "";
    if (this._hass) this._update();
  }

  set hass(hass) {
    this._hass = hass;
    if (this._config) this._update();
  }

  getCardSize() { return 12; }
  getGridOptions() { return { columns: 12, min_columns: 6 }; }
  disconnectedCallback() { clearTimeout(this._typing); }

  /* Data */

  _state(entityId) { return entityId ? this._hass.states[entityId] : undefined; }

  _related(domain, key) {
    const own = this._hass.entities?.[this._config.entity];
    const found = own && Object.values(this._hass.entities).find(
      (e) => e.device_id === own.device_id && e.platform === "haleaf"
        && e.entity_id.startsWith(`${domain}.`) && (!key || e.translation_key === key),
    );
    return found?.entity_id;
  }

  async _do(action) {
    this._error = "";
    try {
      return await action();
    } catch (err) {
      this._error = err?.message || String(err);
      return undefined;
    } finally {
      this._render();
    }
  }

  _service(domain, service, entityId, data = {}) {
    return this._do(() => this._hass.callService(domain, service, data, { entity_id: entityId }));
  }

  _send(type, data = {}) {
    return this._hass.callWS({ type: `haleaf/${type}`, entity_id: this._config.entity, ...data });
  }

  _update() {
    this._sceneState = this._state(this._config.entity);
    this._lightId = this._related("light");
    this._loopId = this._related("select", "loop");
    this._nextId = this._related("button", "next_scene");
    const parts = [this._sceneState, this._state(this._lightId), this._state(this._loopId)];
    const signature = JSON.stringify(parts.map((s) => s && [s.state, s.attributes]));
    if (this._config.community && !this._page && !this._loading && this._sceneState) this._load(true);
    if (signature !== this._signature) {
      this._signature = signature;
      this._render();
    }
  }

  async _load(fresh) {
    const search = ++this._search;
    const page = fresh ? 1 : this._page + 1;
    this._loading = true;
    this._page = page;
    this._render();
    try {
      const reply = await this._send("community/search", { query: this._query, page });
      if (search !== this._search) return;
      this._libraryError = "";
      this._more = reply.more;
      const seen = new Set();
      /* The library holds many copies of the same scene. */
      this._found = [...(fresh ? [] : this._found), ...reply.scenes].filter((scene) => {
        const id = `${scene.name.toLowerCase()}|${scene.palette.join()}`;
        return !seen.has(id) && seen.add(id);
      });
    } catch (err) {
      if (search !== this._search) return;
      this._libraryError = err?.message || String(err);
      this._more = false;
      if (fresh) this._found = [];
    } finally {
      if (search === this._search) {
        this._loading = false;
        this._render();
      }
    }
  }

  _type(value) {
    this._query = value.trim();
    clearTimeout(this._typing);
    if (this._config.community) this._typing = setTimeout(() => this._load(true), 400);
    this._render();
  }

  /* Actions */

  _tap(scene) {
    if (this._edit) {
      const list = this._edit.scenes;
      const index = list.findIndex((s) => same(s, scene));
      if (index >= 0) list.splice(index, 1);
      else list.push(scene);
      this._render();
      return;
    }
    if (scene.key) {
      this._do(async () => {
        await this._send("community/play", { key: scene.key, name: scene.name });
        this._preview = scene;
      });
    } else this._service("select", "select_option", this._config.entity, { option: scene.name });
  }

  _keep(scene) {
    this._do(() => this._send("community/save", { key: scene.key, name: scene.name }));
  }

  _open(loop) {
    const seconds = loop?.seconds ?? 300;
    const unit = seconds % 60 ? 1 : 60;
    this._edit = {
      id: loop?.id,
      name: loop?.name ?? "",
      amount: seconds / unit,
      unit,
      shuffle: loop?.shuffle ?? false,
      scenes: (loop?.scenes ?? []).map((s) => ({ ...s, key: s.key || undefined })),
    };
    this._error = "";
    this._render();
  }

  _saveLoop() {
    const edit = this._edit;
    const seconds = Math.round(edit.amount * edit.unit);
    const name = edit.name.trim();
    if (!name) return this._fail("Enter a name.");
    if (!edit.scenes.length) return this._fail("Select at least one scene.");
    if (!(seconds >= 5 && seconds <= 86400)) return this._fail("Time per scene: 5 s to 24 h.");
    return this._do(async () => {
      await this._send("loop/save", {
        ...(edit.id ? { loop_id: edit.id } : {}),
        name,
        seconds,
        shuffle: edit.shuffle,
        scenes: edit.scenes.map((s) => (s.key ? { name: s.name, key: s.key } : { name: s.name })),
      });
      this._edit = null;
      if (!edit.id) {
        await this._hass.callService("select", "select_option", { option: name }, { entity_id: this._loopId });
      }
    });
  }

  _fail(text) { this._error = text; this._render(); }

  _deleteLoop() {
    const { id, name } = this._edit;
    if (!confirm(`Delete loop "${name}"?`)) return;
    this._do(async () => {
      await this._send("loop/delete", { loop_id: id });
      this._edit = null;
    });
  }

  /* Drawing */

  _build() {
    this._slots = {};
    const slot = (name) => (this._slots[name] = h("div"));
    this._searchField = h("input", {
      class: "field", type: "search", placeholder: "Search scenes", "aria-label": "Search scenes",
      oninput: (e) => this._type(e.target.value),
    });
    this.shadowRoot.replaceChildren(
      h("style", {}, css),
      h("ha-card", {}, slot("now"), slot("loops"), slot("edit"), this._searchField, slot("mine"), slot("community")),
    );
  }

  _render() {
    if (!this._hass || !this._config) return;
    if (!this._slots) this._build();
    const state = this._sceneState;
    const missing = !state || state.state === "unavailable";
    const fill = (name, ...content) => {
      const box = this._slots[name];
      const kept = box.querySelector(".scroll")?.scrollTop;
      box.replaceChildren(...content.flat().filter(Boolean));
      box.hidden = !box.childNodes.length;
      if (kept) { const area = box.querySelector(".scroll"); if (area) area.scrollTop = kept; }
    };
    this._searchField.hidden = missing;
    if (missing) {
      fill("now", h("div", { class: "sub" }, state ? "Lights not connected" : `Entity not found: ${this._config.entity}`));
      ["loops", "edit", "mine", "community"].forEach((name) => fill(name));
      return;
    }
    const mine = state.attributes.scenes || [];
    const playing = state.attributes.playing;
    /* While the slider or a loop field is in use, leave it alone. */
    const focus = this.shadowRoot.activeElement;
    if (!this._sliding) fill("now", this._now(mine, playing, state));
    fill("loops", this._loops());
    if (!(this._edit && this._slots.edit.contains(focus) && focus.matches("input, select") && this._editShown === this._edit)) {
      fill("edit", this._edit && this._editor());
      this._editShown = this._edit;
    } else this._editStatus();
    const query = this._query.toLowerCase();
    const shown = mine.filter((s) => s.name.toLowerCase().includes(query));
    fill("mine", shown.length > 0 && this._section("My Scenes",
      h("div", { class: "grid" }, shown.map((s) => this._tile(s, state.state === s.name)))));
    fill("community", this._config.community && this._section("Community", [
      h("div", { class: "scroll" },
        h("div", { class: "grid" }, this._found.map((s) => this._tile(s, state.state === "unknown" && playing === s.name && (!this._preview || same(this._preview, s) || this._preview.name !== s.name)))),
        this._more && h("div", { class: "row", style: "justify-content:center;padding-top:8px" },
          h("button", { class: "act", disabled: this._loading, onclick: () => this._load(false) }, this._loading ? "Loading…" : "Load more"))),
      this._loading && !this._found.length && h("div", { class: "sub" }, "Loading…"),
      this._libraryError && h("div", { class: "error", role: "alert" }, this._libraryError),
      !this._loading && !this._libraryError && !this._found.length && h("div", { class: "sub" }, "No scenes found"),
    ]));
  }

  _section(title, content) {
    return h("div", { style: "display:grid;gap:10px" }, h("h3", {}, title), content);
  }

  _now(mine, playing, state) {
    const light = this._state(this._lightId);
    const on = light?.state === "on";
    const loops = this._state(this._loopId);
    const all = [...mine, ...this._found, ...(loops?.attributes.loops || []).flatMap((l) => l.scenes)];
    const stored = state.state !== "unknown";
    const scene = playing && ((stored ? mine : [this._preview, ...all.slice(mine.length)])
      .find((s) => s && s.name === playing && s.palette) || null);
    const colors = scene ? gradient(scene.palette) : `rgb(${(light?.attributes.rgb_color || [127, 127, 127]).join()})`;
    const active = loops && loops.state !== "off" && loops.state !== "unavailable" ? loops.state : "";
    const percent = Math.max(1, Math.round((light?.attributes.brightness ?? 0) / 2.55));
    const box = h("div", { class: `now${on ? "" : " off"}` }, h("div", {},
      h("div", { class: "bar", style: `background:${colors}` }),
      h("div", { class: "row" },
        h("div", { class: "grow" },
          h("div", { class: "title" }, playing || "Color"),
          active && h("div", { class: "sub" }, on ? `Loop: ${active}` : `Loop: ${active} (paused)`)),
        this._nextId && h("button", { class: "icon", title: "Next scene", "aria-label": "Next scene",
          onclick: () => this._service("button", "press", this._nextId) }, icon("mdi:skip-next")),
        h("button", { class: "icon", role: "switch", "aria-checked": String(on), title: on ? "Turn off" : "Turn on", "aria-label": "Lights",
          style: on ? "color:var(--primary-color)" : "",
          onclick: () => this._service("light", on ? "turn_off" : "turn_on", this._lightId) }, icon("mdi:power"))),
      h("input", { type: "range", min: 1, max: 100, value: percent, disabled: !on, "aria-label": "Brightness",
        oninput: () => { this._sliding = true; },
        onchange: (e) => {
          this._sliding = false;
          this._service("light", "turn_on", this._lightId, { brightness_pct: Number(e.target.value) });
        } })));
    if (on) box.style.setProperty("--hl-now", colors);
    return [box, this._error && !this._edit && h("div", { class: "error", role: "alert", style: "margin-top:8px" }, this._error)];
  }

  _loops() {
    const state = this._state(this._loopId);
    if (!state) return null;
    const admin = this._hass.user?.is_admin;
    const loops = state.attributes.loops || [];
    if (!loops.length && !admin) return null;
    return h("div", { style: "display:grid;gap:10px" },
      h("div", { class: "row" }, h("h3", {}, "Loops"),
        admin && !this._edit && h("button", { class: "act", onclick: () => this._open() }, "New loop")),
      loops.length > 0 && h("div", { class: "chips" }, loops.map((loop) => {
        const on = state.state === loop.name;
        return h("div", { class: `chip${on ? " on" : ""}` },
          h("button", { "aria-pressed": String(on), title: on ? "Stop" : "Start",
            onclick: () => this._service("select", "select_option", this._loopId, { option: on ? "off" : loop.name }) },
          icon(on ? "mdi:stop" : "mdi:play"), loop.name,
          h("span", { class: "sub" }, `${loop.scenes.length} × ${duration(loop.seconds)}`)),
          admin && h("button", { title: "Edit loop", "aria-label": `Edit ${loop.name}`, onclick: () => this._open(loop) }, icon("mdi:pencil-outline")));
      })));
  }

  _editor() {
    const edit = this._edit;
    const box = h("div", { class: "edit" },
      h("div", { class: "sub", id: "count" }),
      h("input", { class: "field", placeholder: "Name", "aria-label": "Name", maxlength: 50, value: edit.name, oninput: (e) => { edit.name = e.target.value; } }),
      h("div", { class: "row wrap" },
        h("span", {}, "Time per scene"),
        h("input", { class: "field short", type: "number", min: 1, step: "any", "aria-label": "Time per scene", value: edit.amount, oninput: (e) => { edit.amount = Number(e.target.value); } }),
        h("select", { class: "field", "aria-label": "Unit", onchange: (e) => { edit.unit = Number(e.target.value); } },
          [[1, "s"], [60, "min"], [3600, "h"]].map(([value, text]) => h("option", { value, selected: value === edit.unit }, text))),
        h("label", { class: "row" }, h("input", { type: "checkbox", checked: edit.shuffle, onchange: (e) => { edit.shuffle = e.target.checked; } }), "Shuffle")),
      h("div", { class: "error", id: "problem", role: "alert" }),
      h("div", { class: "row wrap" },
        h("button", { class: "act fill", onclick: () => this._saveLoop() }, edit.id ? "Save" : "Save and start"),
        h("button", { class: "act", onclick: () => { this._edit = null; this._error = ""; this._render(); } }, "Cancel"),
        edit.id && h("button", { class: "act del", onclick: () => this._deleteLoop() }, "Delete")));
    this._editStatus(box);
    return box;
  }

  _editStatus(box = this._slots.edit) {
    const { scenes } = this._edit;
    box.querySelector("#count").textContent = scenes.length
      ? scenes.map((s, i) => `${i + 1}. ${s.name}`).join("  ")
      : "Tap scenes in the order they should play.";
    box.querySelector("#problem").textContent = this._error;
  }

  _tile(scene, playing) {
    const number = this._edit ? this._edit.scenes.findIndex((s) => same(s, scene)) + 1 : 0;
    const keep = scene.key && !this._edit && this._hass.user?.is_admin;
    return h("div", { class: `tile${(this._edit ? number : playing) ? " on" : ""}${keep ? " keep" : ""}` },
      h("button", { class: "main", title: scene.name, "aria-pressed": String(Boolean(this._edit ? number : playing)), onclick: () => this._tap(scene) },
        h("div", { class: "bar", style: `background:${gradient(scene.palette)}` }),
        h("div", { class: "name" }, scene.rhythm && icon("mdi:music-note"), h("span", {}, scene.name))),
      keep && h("button", { class: "icon", title: "Add to My Scenes", "aria-label": `Add ${scene.name} to My Scenes`, onclick: () => this._keep(scene) }, icon("mdi:plus")),
      number > 0 && h("div", { class: "num" }, String(number)));
  }
}

if (!customElements.get("haleaf-card")) {
  customElements.define("haleaf-card", HALeafCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "haleaf-card",
    name: "HALeaf",
    description: "Scenes, community scenes and loops",
    preview: false,
  });
}
