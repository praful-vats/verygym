const DEFAULT_BACKEND = "https://54.66.27.199.sslip.io";
const STORAGE_KEY = "verigym.console.connection";
const API = "/api/v1";
const MAX_EVENTS = 200;
const terminalStatuses = new Set(["completed", "failed", "cancelled", "timed_out"]);

export function normalizeBackend(value) {
  let url;
  try {
    url = new URL(value.trim());
  } catch {
    throw new Error("Enter a complete backend URL.");
  }
  const local = url.protocol === "http:" && ["localhost", "127.0.0.1"].includes(url.hostname);
  if ((!local && url.protocol !== "https:") || url.username || url.password ||
      url.pathname !== "/" || url.search || url.hash) {
    throw new Error("Use an HTTPS origin or a local HTTP origin without a path.");
  }
  return url.origin;
}

export function seedBody(value) {
  const seed = value.trim();
  if (!/^\d{1,19}$/.test(seed) || BigInt(seed) > 9223372036854775807n) {
    throw new Error("Enter a seed between 0 and 9223372036854775807.");
  }
  return '{"seed":' + BigInt(seed).toString() + '}';
}

export function parseEventChunk(buffer, onEvent) {
  let boundary;
  while ((boundary = /\r?\n\r?\n/.exec(buffer))) {
    if (boundary.index > 1024 * 1024) throw new Error("The event stream returned an oversized record.");
    const data = buffer.slice(0, boundary.index).split(/\r?\n/)
      .filter(line => line.startsWith("data:"))
      .map(line => line.slice(5).replace(/^ /, ""));
    buffer = buffer.slice(boundary.index + boundary[0].length);
    if (data.length) {
      onEvent(JSON.parse(data.join("\n")));
    }
  }
  if (buffer.length > 1024 * 1024) {
    throw new Error("The event stream returned an oversized record.");
  }
  return buffer;
}

class ApiError extends Error {
  constructor(status, error) {
    super(typeof error?.error?.message === "string" ? error.error.message : "API request failed (" + status + ").");
    this.status = status;
  }
}

export async function apiRequest(connection, path, options = {}) {
  const { method = "GET", body, headers, signal = connection.signal, stream = false } = options;
  const requestHeaders = new Headers(headers);
  if (connection.token) requestHeaders.set("Authorization", "Bearer " + connection.token);
  if (body !== undefined) requestHeaders.set("Content-Type", "application/json");
  const response = await fetch(connection.backend + API + path, {
    method, body, headers: requestHeaders, signal,
    credentials: "omit", redirect: "error", cache: "no-store", referrerPolicy: "no-referrer",
  });
  if (!response.ok) {
    throw new ApiError(response.status, await response.json().catch(() => null));
  }
  return stream ? response : response.json();
}

function storageRead() {
  try {
    const saved = JSON.parse(sessionStorage.getItem(STORAGE_KEY));
    return {
      backend: normalizeBackend(saved?.backend ?? DEFAULT_BACKEND),
      token: typeof saved?.token === "string" ? saved.token : "",
    };
  } catch {
    return { backend: DEFAULT_BACKEND, token: "" };
  }
}

function storageWrite(backend, token) {
  try {
    sessionStorage.setItem(STORAGE_KEY, JSON.stringify({ backend, token }));
  } catch {
    // A session can still work in memory when storage is unavailable.
  }
}

function wait(milliseconds, signal) {
  return new Promise(resolve => {
    if (signal.aborted) {
      resolve();
      return;
    }
    const finish = () => {
      clearTimeout(timer);
      signal.removeEventListener("abort", finish);
      resolve();
    };
    const timer = setTimeout(finish, milliseconds);
    signal.addEventListener("abort", finish, { once: true });
  });
}

function boot() {
  const $ = id => document.getElementById(id);
  const field = (id, message = "", tone = "") => {
    const node = $(id);
    node.textContent = message;
    node.dataset.tone = tone;
  };
  const saved = storageRead();
  let backend = saved.backend;
  let connection;
  let view;
  let projects = [];
  let tasks = [];
  let ready = false;
  let launching = false;
  let launchAttempt;
  let histories = new Map();

  const named = value => value ? String(value).replaceAll("_", " ") : "-";
  const pathPart = value => encodeURIComponent(String(value));
  const abortView = () => view?.controller.abort();
  const isCurrent = current => connection === current && !current.signal.aborted;
  const isWatching = runView => view === runView && !runView.signal.aborted && isCurrent(runView.connection);
  const cleanupFinished = run => terminalStatuses.has(run.status) &&
    ["complete", "cleanup_failed"].includes(run.cleanup_status);

  function displayError(error) {
    return error instanceof TypeError
      ? "Could not reach the backend. Check the URL and its CORS configuration."
      : error.message;
  }

  function selectOptions(select, placeholder, items, key, label, previous = "") {
    select.replaceChildren(new Option(placeholder, ""), ...items.map(item => new Option(label(item), key(item))));
    if (items.some(item => key(item) === previous)) select.value = previous;
    select.disabled = items.length === 0;
  }

  function refreshControls() {
    const project = projects.find(item => item.id === $("project").value);
    const task = tasks.find(item => item.task_id === $("task").value);
    $("launch").disabled = !ready || launching || !project || project.role === "viewer" || task?.task_id !== "VG001";
    $("refresh-runs").disabled = !ready || !project;
    $("task-note").hidden = !task;
    field("task-note", task ? task.task_id === "VG001" ? task.description : "Reference launch is available for VG001." : "");
  }

  function setBackend(value) {
    backend = normalizeBackend(value);
    $("backend").value = backend;
    $("api-docs").href = backend + "/docs";
  }

  function setMode() {
    const login = $("auth-form").elements["auth-mode"].value === "login";
    $("login-fields").hidden = !login;
    $("email").disabled = !login;
    $("password").disabled = !login;
    $("token-fields").hidden = login;
    $("token").disabled = login;
    $("auth-submit").textContent = login ? "Sign in" : "Connect";
  }

  function resetConnection(token = "") {
    connection?.controller.abort();
    abortView();
    const controller = new AbortController();
    connection = { backend, token, controller, signal: controller.signal };
    ready = false;
    launching = false;
    projects = [];
    tasks = [];
    histories = new Map();
    launchAttempt = undefined;
    view = undefined;
    selectOptions($("project"), "Connect to load projects", [], item => item.id, () => "");
    selectOptions($("task"), "Connect to load tasks", [], item => item.task_id, () => "");
    selectOptions($("history"), "No runs loaded", [], item => item.run_id, () => "");
    $("auth-form").hidden = false;
    $("auth-submit").disabled = false;
    $("disconnect").hidden = true;
    $("password").value = "";
    $("token").value = "";
    field("connection-status", "Disconnected");
    field("connection-message");
    field("launch-message");
    field("history-message");
    field("run-message");
    field("stream-status", "Idle");
    clearEvents(false);
    renderRun();
    refreshControls();
    storageWrite(backend, "");
    return connection;
  }

  function expire(current, error) {
    if (!isCurrent(current) || error.status !== 401) return false;
    resetConnection();
    field("connection-message", "Your session ended. Sign in again or enter a new token.", "error");
    return true;
  }

  async function loadCatalog(current) {
    const [projectList, taskList] = await Promise.all([
      apiRequest(current, "/projects"),
      apiRequest(current, "/tasks"),
    ]);
    if (!isCurrent(current)) return;
    projects = projectList;
    tasks = taskList;
    selectOptions($("project"), "Select a project", projects, item => item.id, item => item.name, projects[0]?.id);
    selectOptions($("task"), "Select a benchmark", tasks, item => item.task_id,
      item => item.task_id + " � " + item.title, tasks.find(item => item.task_id === "VG001")?.task_id);
    ready = true;
    storageWrite(backend, current.token);
    $("auth-form").hidden = true;
    $("disconnect").hidden = false;
    field("connection-status", "Connected", "success");
    field("connection-message", projects.length ? "" : "Your account has no projects.");
    refreshControls();
    await loadHistory();
  }

  async function loadHistory() {
    const projectId = $("project").value;
    const current = connection;
    const selectedRun = view?.run.run_id;
    if (!ready || !projectId) {
      selectOptions($("history"), "Select a project first", [], item => item.run_id, () => "");
      return;
    }
    try {
      const query = new URLSearchParams({ project_id: projectId, limit: "20" });
      const runs = await apiRequest(current, "/runs?" + query);
      if (!isCurrent(current) || $("project").value !== projectId) return;
      histories = new Map(runs.map(run => [run.run_id, run]));
      selectOptions($("history"), runs.length ? "Select a run" : "No runs yet", runs, run => run.run_id,
        run => run.run_id.slice(0, 8) + " � " + named(run.status), selectedRun);
      field("history-message");
    } catch (error) {
      if (isCurrent(current) && $("project").value === projectId && !expire(current, error)) {
        field("history-message", displayError(error), "error");
      }
    }
  }

  function renderRun() {
    const run = view?.run;
    const status = run?.status;
    field("run-subtitle", run ? "Run " + run.run_id : "Launch or select a run to review its results.");
    field("run-status", status ? named(status) : "No run",
      status === "completed" ? "success" : terminalStatuses.has(status) ? "error" : status ? "active" : "");
    field("run-outcome", named(run?.functional_outcome), run?.functional_outcome === "pass" ? "success" : run?.functional_outcome === "fail" ? "error" : "");
    field("run-integrity", named(run?.integrity_outcome), run?.integrity_outcome === "fail" ? "error" : "");
    field("run-reward", Number.isFinite(run?.reward) ? String(run.reward) : "-");
    field("run-qc", named(run?.qc_disposition));
    field("trace-hash", run?.trace_root_hash || "-");
    $("copy-hash").disabled = !run?.trace_root_hash;
    $("export-demo").hidden = view?.demo || run?.status !== "completed" || !run?.trace_root_hash;
    field("run-message", run?.failure_code ? "Run error � " + named(run.failure_code) : "",
      run?.failure_code ? "error" : "");
  }

  function clearEvents(hasRun) {
    $("event-browser").hidden = true;
    $("events-empty").hidden = false;
    $("events").replaceChildren();
    $("events-empty").querySelector("h3").textContent = hasRun ? "Waiting for events" : "No run selected";
    $("events-empty").querySelector("p").textContent = hasRun
      ? "Events appear as they are committed by the backend."
      : "Choose a recent run or launch VG001 to see its events here.";
    field("event-summary", "No events loaded");
    field("event-json");
    field("event-title", "Event details");
  }

  function focusEvent(row, event) {
    $("events").querySelector('[aria-current="true"]')?.removeAttribute("aria-current");
    row.setAttribute("aria-current", "true");
    field("event-title", named(event.event_type).toLowerCase());
    field("event-json", JSON.stringify(event, null, 2));
  }

  function recordEvent(runView, event) {
    if (!isWatching(runView) || event.run_id !== runView.run.run_id ||
        !Number.isSafeInteger(event.sequence) || event.sequence <= runView.cursor) return;
    runView.cursor = event.sequence;
    if (!runView.demo && event.event_type === "RUN_STATE_CHANGED" && typeof event.payload?.status === "string") {
      runView.run.status = event.payload.status;
      renderRun();
    }
    const item = document.createElement("li");
    const button = document.createElement("button");
    const sequence = document.createElement("span");
    const name = document.createElement("span");
    const actor = document.createElement("small");
    button.type = "button";
    button.className = "event-row";
    sequence.className = "event-sequence";
    sequence.textContent = String(event.sequence).padStart(3, "0");
    name.className = "event-name";
    name.textContent = named(event.event_type).toLowerCase();
    actor.className = "event-actor";
    actor.textContent = named(event.actor);
    name.append(actor);
    button.append(sequence, name);
    button.addEventListener("click", () => focusEvent(button, event));
    item.append(button);
    $("events").prepend(item);
    if ($("events").childElementCount > MAX_EVENTS) $("events").lastElementChild.remove();
    if (!$("events").querySelector('[aria-current="true"]')) focusEvent(button, event);
    $("events-empty").hidden = true;
    $("event-browser").hidden = false;
    const total = event.sequence + 1;
    field("event-summary", total > MAX_EVENTS
      ? "Latest " + MAX_EVENTS + " of " + total + " events"
      : total + (total === 1 ? " event" : " events"));
  }

  async function streamEvents(runView) {
    const headers = { Accept: "text/event-stream" };
    if (runView.cursor >= 0) headers["Last-Event-ID"] = String(runView.cursor);
    const response = await apiRequest(runView.connection, runView.path + "/stream",
      { headers, stream: true, signal: runView.signal });
    if (!response.headers.get("content-type")?.startsWith("text/event-stream") || !response.body) {
      throw new Error("The backend did not return an event stream.");
    }
    if (!isWatching(runView)) return;
    field("stream-status", "Live", "success");
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let pending = "";
    try {
      while (isWatching(runView)) {
        const { value, done } = await reader.read();
        if (done) break;
        pending = parseEventChunk(pending + decoder.decode(value, { stream: true }), event => recordEvent(runView, event));
      }
    } finally {
      await reader.cancel().catch(() => {});
      reader.releaseLock();
    }
  }

  async function refreshRun(runView) {
    const current = await apiRequest(runView.connection, runView.path, { signal: runView.signal });
    if (!isWatching(runView)) return;
    runView.run = current;
    renderRun();
  }

  async function watchRun(runView) {
    let failures = 0;
    while (isWatching(runView)) {
      let caughtUp = false;
      try {
        await streamEvents(runView);
        caughtUp = true;
        failures = 0;
      } catch (error) {
        if (!isWatching(runView) || expire(runView.connection, error)) return;
        failures += 1;
        field("stream-status", "Reconnecting", "active");
        try {
          const path = runView.path + "/events?limit=100&after=" + runView.cursor;
          const events = await apiRequest(runView.connection, path, { signal: runView.signal });
          for (const event of events) recordEvent(runView, event);
          caughtUp = events.length < 100;
          if (isWatching(runView)) field("stream-status", "Polling", "active");
        } catch (pollError) {
          if (expire(runView.connection, pollError)) return;
        }
      }
      if (!isWatching(runView)) return;
      try {
        await refreshRun(runView);
      } catch (error) {
        if (!isWatching(runView) || expire(runView.connection, error)) return;
        caughtUp = false;
        field("stream-status", "Reconnecting", "active");
      }
      if (!isWatching(runView)) return;
      if (cleanupFinished(runView.run) && caughtUp) {
        field("stream-status", "Closed");
        return;
      }
      await wait(Math.min(8000, 1000 * 2 ** Math.min(failures, 3)), runView.signal);
    }
  }

  function openRun(run) {
    abortView();
    const controller = new AbortController();
    view = { run, connection, controller, signal: controller.signal, cursor: -1, path: "/runs/" + pathPart(run.run_id) };
    clearEvents(true);
    renderRun();
    field("stream-status", "Connecting", "active");
    void watchRun(view);
  }

  $("view-demo").addEventListener("click", async () => {
    field("demo-message", "Loading recording.");
    try {
      const response = await fetch("./demo-run.json");
      if (!response.ok) throw new Error("Recording unavailable");
      const { run, events } = await response.json();
      if (run.run_id !== "vg001-demo" || run.status !== "completed" || !Array.isArray(events) || !events.length) {
        throw new Error("Invalid recording");
      }
      abortView();
      const controller = new AbortController();
      view = { run, connection, controller, signal: controller.signal, cursor: -1, demo: true };
      clearEvents(true);
      renderRun();
      for (const event of events) recordEvent(view, event);
      field("run-subtitle", "VG001 � Public recording");
      field("stream-status", "Recorded");
      field("demo-message");
      $("run-title").scrollIntoView({ block: "start" });
    } catch {
      field("demo-message", "A public VG001 recording is not available yet.", "error");
    }
  });

  $("export-demo").addEventListener("click", async () => {
    const current = view;
    if (!current || current.demo || current.run.status !== "completed") return;
    $("export-demo").disabled = true;
    try {
      const run = current.run;
      const events = [];
      let cursor = -1;
      for (;;) {
        const page = await apiRequest(current.connection, current.path + "/events?limit=100&after=" + cursor,
          { signal: current.signal });
        if (!isWatching(current)) return;
        for (const event of page) {
          if (!Number.isSafeInteger(event.sequence) || event.sequence <= cursor) throw new Error("Invalid event order");
          cursor = event.sequence;
          events.push({
            run_id: "vg001-demo", sequence: cursor, event_type: event.event_type, actor: event.actor,
          });
        }
        if (page.length < 100) break;
      }
      const recording = { run: {
        run_id: "vg001-demo", status: run.status, reward: run.reward, trace_root_hash: run.trace_root_hash,
        functional_outcome: run.functional_outcome, integrity_outcome: run.integrity_outcome,
        qc_disposition: run.qc_disposition,
      }, events };
      const url = URL.createObjectURL(new Blob([JSON.stringify(recording, null, 2)], { type: "application/json" }));
      const download = document.createElement("a");
      download.href = url;
      download.download = "demo-run.json";
      download.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      field("run-message", "Demo recording exported.", "success");
    } catch (error) {
      if (isWatching(current) && !expire(current.connection, error)) field("run-message", displayError(error), "error");
    } finally {
      $("export-demo").disabled = false;
    }
  });

  $("backend-form").addEventListener("submit", event => {
    event.preventDefault();
    try {
      const previous = backend;
      setBackend($("backend").value);
      if (backend !== previous) {
        resetConnection();
        field("connection-message", "Backend changed. Connect to the new backend.");
      } else {
        field("connection-message", "Backend URL is set.");
      }
    } catch (error) {
      field("connection-message", error.message, "error");
    }
  });

  $("auth-form").addEventListener("change", event => {
    if (event.target.name === "auth-mode") setMode();
  });

  $("auth-form").addEventListener("submit", async event => {
    event.preventDefault();
    let current;
    try {
      setBackend($("backend").value);
      const login = $("auth-form").elements["auth-mode"].value === "login";
      const email = $("email").value.trim();
      const password = $("password").value;
      const token = $("token").value.trim().replace(/^Bearer\s+/i, "");
      current = resetConnection(login ? "" : token);
      $("auth-submit").disabled = true;
      field("connection-status", "Connecting", "active");
      if (login) {
        const result = await apiRequest(current, "/auth/login", {
          method: "POST", body: JSON.stringify({ email, password }),
        });
        current.token = result.access_token;
      }
      if (!isCurrent(current)) return;
      if (!current.token) throw new Error("An access token is required.");
      await loadCatalog(current);
    } catch (error) {
      if (!current || isCurrent(current)) {
        if (current) resetConnection();
        field("connection-message", displayError(error), "error");
      }
    }
  });

  $("disconnect").addEventListener("click", () => {
    resetConnection();
    field("connection-message", "Disconnected from this tab.");
  });

  $("project").addEventListener("change", () => {
    $("history").replaceChildren(new Option("Loading runs.", ""));
    $("history").disabled = true;
    histories.clear();
    refreshControls();
    void loadHistory();
  });
  $("task").addEventListener("change", refreshControls);
  $("refresh-runs").addEventListener("click", () => void loadHistory());
  $("history").addEventListener("change", () => {
    const run = histories.get($("history").value);
    if (run) openRun(run);
  });

  $("launch-form").addEventListener("submit", async event => {
    event.preventDefault();
    if ($("launch").disabled) return;
    const current = connection;
    const projectId = $("project").value;
    const taskId = $("task").value;
    launching = true;
    refreshControls();
    field("launch-message", "Creating seeded instance.");
    try {
      const body = seedBody($("seed").value);
      const intent = projectId + "/" + taskId + "/" + body;
      if (launchAttempt?.intent !== intent) launchAttempt = { intent, key: crypto.randomUUID() };
      const key = launchAttempt.key;
      const instance = await apiRequest(current, "/tasks/" + pathPart(taskId) + "/instances", { method: "POST", body });
      if (!isCurrent(current)) return;
      field("launch-message", "Queueing reference run.");
      const query = new URLSearchParams({ project_id: projectId });
      const run = await apiRequest(current, "/runs?" + query, {
        method: "POST",
        body: JSON.stringify({
          instance_id: instance.instance_id, idempotency_key: key,
          model: { provider: "reference", model_id: "vg001-selectin-v1" },
        }),
      });
      if (!isCurrent(current)) return;
      launchAttempt = undefined;
      field("launch-message", "Run submitted.", "success");
      openRun(run);
      void loadHistory();
    } catch (error) {
      if (isCurrent(current) && !expire(current, error)) field("launch-message", displayError(error), "error");
    } finally {
      if (isCurrent(current)) {
        launching = false;
        refreshControls();
      }
    }
  });

  $("copy-hash").addEventListener("click", async () => {
    const run = view?.run;
    if (!run?.trace_root_hash) return;
    try {
      await navigator.clipboard.writeText(run.trace_root_hash);
      if (view?.run === run) field("run-message", "Trace root hash copied.", "success");
    } catch {
      if (view?.run === run) field("run-message", "Select the trace hash to copy it.", "error");
    }
  });

  setBackend(saved.backend);
  setMode();
  const current = resetConnection(saved.token);
  if (saved.token) {
    field("connection-status", "Connecting", "active");
    $("auth-submit").disabled = true;
    void loadCatalog(current).catch(error => {
      if (!isCurrent(current)) return;
      if (!expire(current, error)) {
        resetConnection();
        field("connection-message", displayError(error), "error");
      }
    });
  }
}

if (typeof document !== "undefined") boot();
