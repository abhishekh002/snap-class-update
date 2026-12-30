import {test} from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import vm from "node:vm";

const read = path => readFileSync(new URL("../src/ui/" + path, import.meta.url), "utf8");
const page = read("exam-platform/index.html");
const section = (from, to) => page.slice(page.indexOf(from), page.indexOf(to, page.indexOf(from)));

function controls() {
  const attributes = new Map();
  return {
    setAttribute: (name, value) => attributes.set(name, value),
    hasAttribute: name => attributes.has(name),
    removeAttribute: name => attributes.delete(name),
  };
}

test("exam countdown cannot unlock Start while permission is pending", async () => {
  const form = controls();
  const start = {id:"start-test", textContent:"Start test", form, isConnected:true};
  form.querySelectorAll = () => [start];
  const fields = {"#start-test":start, "#deadline-countdown":{}, "#test-status":{}};
  const context = vm.createContext({
    $: selector => fields[selector],
    testStarted:false,
    currentTest: {starts_at:new Date(Date.now()-1000), deadline_at:new Date(Date.now()+60000)},
  });
  vm.runInContext(section("async function withPendingAction", "function renderAuth") +
    section("function updateLandingStatus", "// Student admission"), context);
  let release;
  const request = context.withPendingAction(start, "Starting", () => new Promise(resolve => { release=resolve; }));
  context.updateLandingStatus();
  assert.equal(start.disabled, true);
  assert.equal(start.textContent, "Starting");
  await context.withPendingAction(start, "Starting", () => assert.fail("duplicate request"));
  release();
  await request;
  assert.equal(start.disabled, false);
  assert.equal(start.textContent, "Start test");
  assert.equal(form.hasAttribute("aria-busy"), false);
  await assert.rejects(context.withPendingAction(start, "Starting", async () => {throw Error("Denied");}));
  assert.equal(start.disabled, false);
  context.currentTest.deadline_at = new Date(0);
  context.updateLandingStatus();
  assert.equal(start.disabled, true);
});

test("a pending Streamlit action ignores repeat clicks and releases after rerun", () => {
  let release, running = true;
  const handlers = {};
  const document = {
    currentScript:{isConnected:true}, querySelector:() => running,
    addEventListener:(type, fn) => {handlers[type]=fn;},
  };
  vm.runInNewContext(read("shared/submit_guard.js"), {
    document, MutationObserver:class { observe() {} }, setTimeout:fn => {release=fn;},
  });
  let stale = true;
  const button = {...controls(), isConnected:true, closest:()=>stale};
  let blocked = 0;
  const submit = () => handlers.click({target:{closest:()=>button}, preventDefault(){}, stopImmediatePropagation(){blocked++;}});
  submit();
  submit();
  assert.equal(blocked, 1);
  release();
  submit();
  assert.equal(blocked, 2);
  stale = false;
  release();
  assert.equal(button.hasAttribute("aria-busy"), true);
  const form = {querySelector:()=>button.hasAttribute("data-nx-pending")};
  handlers.keydown({key:"Enter", target:{closest:()=>form}, preventDefault(){}, stopImmediatePropagation(){blocked++;}});
  assert.equal(blocked, 3);
  running = false;
  release();
  assert.equal(button.hasAttribute("aria-busy"), false);
  submit();
  assert.equal(blocked, 3);
});
