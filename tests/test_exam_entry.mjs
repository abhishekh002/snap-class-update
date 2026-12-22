import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { runInNewContext } from "node:vm";

// Exercise the real component message handler with an isolated parent and camera.
const script = readFileSync(new URL("../src/ui/live_test_monitor/exam.js", import.meta.url), "utf8");

function entry() {
  const messages = [], timers = [], elements = new Map();
  const parent = {postMessage: message => messages.push(message)};
  const origin = "https://example.test";
  let receive, capture, retry;
  function element(id) {
    if (!elements.has(id)) elements.set(id, {
      hidden: true, classList: {toggle() {}}, parentElement: {classList: {toggle() {}}},
      play: async () => {}, append() {}, setAttribute() {}, focus() {}, addEventListener() {},
      querySelector: () => ({}), replaceChildren(...nodes) { this.children = nodes; },
    });
    return elements.get(id);
  }
  runInNewContext(script.replace(/^import .*monitor\.js";/, ""), {
    createMonitor: callbacks => {
      capture = callbacks.verify;
      return {activate: () => true, retry: message => { retry = message; }};
    },
    document: {getElementById: element, createElement: () => element(Symbol())},
    window: {parent, location: {origin}, scrollTo() {}, addEventListener: (_, fn) => { receive = fn; }},
    crypto: {randomUUID: () => String(messages.length)},
    setTimeout: fn => timers.push(fn), setInterval: () => 1,
  });
  const render = args => receive({source: parent, origin, data: {type: "streamlit:render", args}});
  render({student_id: "7", title: "Unit test", duration: 30});
  capture("sample");
  const id = messages.at(-1).value.id;
  const reply = {
    status: "open", verified: true, matched_face_id: 7, access: "fixture",
    questions: [{question: "Question A", options: ["A", "B"], max_marks: 1}],
    answers: [{answer: null}], server_time: "2030-01-01T12:00:00Z", ends_at: "2030-01-01T12:30:00Z",
  };
  return {
    messages, timers, element, retry: () => retry,
    respond: (changes = {}, reply_id = id) => render({reply_id, reply: {...reply, ...changes}}),
  };
}

test("a missed reply can open the same attempt without resending the capture", () => {
  const room = entry();
  room.respond({}, "stale");
  assert.ok(room.element("exam").hidden);
  room.timers.shift()();
  assert.equal(room.messages.at(-1).type, "streamlit:componentReady");
  room.respond();
  assert.equal(room.element("exam").hidden, false);
  assert.equal(room.element("question").textContent, "Question A");
  assert.equal(room.element("time").textContent, "30:00");
  room.timers.shift()();
  assert.deepEqual(room.messages.filter(m => m.value).map(m => m.value.action), ["verify", "opened"]);
});

test("wrong identity or negative verification leaves the exam closed", () => {
  for (const invalid of [{matched_face_id: "8"}, {verified: false}, {verified: "false"}]) {
    const room = entry();
    room.respond(invalid);
    assert.ok(room.element("exam").hidden);
    assert.match(room.retry(), /could not confirm/);
  }
});

test("timeout clears the frame and ignores a late successful reply", () => {
  const room = entry();
  for (let i = 0; i < 9; i++) room.timers.shift()();
  assert.match(room.retry(), /retry setup/);
  room.respond();
  assert.equal(room.messages.at(-1).value.action, "clear");
  assert.ok(room.element("exam").hidden);
});
