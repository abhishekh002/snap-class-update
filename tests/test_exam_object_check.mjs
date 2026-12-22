import test from "node:test";
import assert from "node:assert/strict";
import { createObjectCheck } from "../src/ui/live_test_monitor/object_check.js";

function detection(categoryName = "cell phone", score = 0.85, originX = 100) {
  return {
    categories: [{ categoryName, score }],
    boundingBox: { originX, originY: 50, width: 60, height: 110 },
  };
}

function camera() {
  let now = 0;
  const check = createObjectCheck({ detectForVideo: detections => ({ detections }) });
  return (detections, elapsed = 500) => check(detections, now += elapsed);
}

test("weak or brief phone predictions never produce a warning", () => {
  const frame = camera();
  for (let i = 0; i < 30; i++) {
    assert.equal(frame([detection("cell phone", 0.28)]), null);
  }
  for (const sample of [[detection()], [detection()], [], [detection()], [detection()]]) {
    assert.equal(frame(sample), null);
  }
});

test("different items, duplicates and distant boxes do not combine", () => {
  const frame = camera();
  for (const label of ["book", "cell phone", "remote", "book", "mobile phone"]) {
    assert.equal(frame([detection(label)]), null);
  }
  for (const x of [400, 100, 400, 100, 400]) {
    const phone = detection("cell phone", 0.9, x);
    assert.equal(frame([phone, phone, phone, phone]), null);
  }
});

test("a consistent phone with small movements and alternate labels triggers a warning", () => {
  const frame = camera();
  assert.equal(frame([detection()]), null);
  assert.equal(frame([detection("Mobile Phone", 0.78, 108)]), null);
  assert.equal(frame([detection("person"), detection("cell phone", 0.75, 120)]), null);
  assert.equal(frame([detection("mobile phone", 0.86, 125)]), "phone");
  assert.equal(frame([detection()]), null);
});

test("rapid polling, stale samples and invalid phone boxes cannot confirm a phone", () => {
  const frame = camera();
  for (let i = 0; i < 10; i++) assert.equal(frame([detection()], 100), null);
  for (const interval of [6000, 500, 500, 2500]) {
    assert.equal(frame([detection()], interval), null);
  }
  for (const box of [undefined, {}, { ...detection().boundingBox, width: 0 }]) {
    assert.equal(frame([{ ...detection(), boundingBox: box }]), null);
  }
});

test("books and remotes still warn on consecutive detections of the same item", () => {
  const frame = camera();
  for (const label of ["book", "remote"]) {
    assert.equal(frame([detection(label)]), null);
    assert.equal(frame([detection("cell phone", 0.21), detection(label)]), label);
  }
});
