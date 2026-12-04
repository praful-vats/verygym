import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { apiRequest, normalizeBackend, parseEventChunk, seedBody } from "../../frontend/app.js";

test("accepts HTTPS origins and local HTTP, rejects unsafe URL components", () => {
  assert.equal(normalizeBackend(" https://example.test/ "), "https://example.test");
  assert.equal(normalizeBackend("http://localhost:8400"), "http://localhost:8400");
  for (const input of ["http://example.test", "https://example.test/v1", "https://user:password@example.test",
                       "https://example.test?x=1", "https://example.test#x", "javascript:void(0)"]) {
    assert.throws(() => normalizeBackend(input));
  }
});

test("preserves a 64-bit seed through JSON request serialization", () => {
  assert.equal(seedBody("9223372036854775807"), '{"seed":9223372036854775807}');
  assert.equal(seedBody("00011"), '{"seed":11}');
  assert.throws(() => seedBody("9223372036854775808"));
  assert.throws(() => seedBody("1e10"));
});

test("decodes split SSE records and ignores heartbeats", () => {
  const records = [];
  const add = entry => records.push(entry);
  const tail = parseEventChunk(': waiting\r\n\r\nid: 8\r\ndata: {"sequence":8}\r', add);
  assert.equal(records.length, 0);
  assert.equal(parseEventChunk(tail + '\n\r\nid: 9\ndata: {"sequence":\ndata: 9}\n\n', add), "");
  assert.deepEqual(records, [{ sequence: 8 }, { sequence: 9 }]);
});

test("sends bearer and stream resume headers to the configured API origin", async t => {
  const connection = { backend: "https://example.test", token: "sample-test-value" };
  const fetchMock = t.mock.method(globalThis, "fetch", async () => new Response("", {
    headers: { "Content-Type": "text/event-stream" },
  }));
  await apiRequest(connection, "/runs/some-run/stream", { stream: true, headers: { "Last-Event-ID": "7" } });
  const [url, request] = fetchMock.mock.calls[0].arguments;
  assert.equal(url, "https://example.test/api/v1/runs/some-run/stream");
  assert.equal(request.headers.get("authorization"), "Bearer sample-test-value");
  assert.equal(request.headers.get("last-event-id"), "7");
  assert.equal(request.redirect, "error");
  assert.equal(request.credentials, "omit");
});

test("has HTML controls for the JavaScript bindings and uses relative assets", () => {
  const html = readFileSync(new URL("../../frontend/index.html", import.meta.url), "utf8");
  const source = readFileSync(new URL("../../frontend/app.js", import.meta.url), "utf8");
  const ids = new Set([...html.matchAll(/\bid="([^"]+)"/g)].map(match => match[1]));
  for (const [, id] of source.matchAll(/(?:\$|field)\("([^"]+)"/g)) {
    assert.ok(ids.has(id), "Missing HTML element " + id);
  }
  assert.match(html, /src="\.\/app\.js"/);
  assert.match(html, /href="\.\/styles\.css"/);
});
