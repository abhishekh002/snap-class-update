import {createMonitor} from "./monitor.js";

const byId = id => document.getElementById(id);
const write = (id, value) => { byId(id).textContent = value; };
const show = (id, visible) => { byId(id).hidden = !visible; };
const message = (type, data = {}) => window.parent.postMessage({
  isStreamlitMessage:true, type:"streamlit:" + type, ...data,
}, window.location.origin);
const nonce = () => crypto.randomUUID();
let pending, setup, session, endRequest, interruptedBeforeOpen;
let answers = [], current = 0, revision = 0, saved = 0;
let saveTimeout, clockInterval, warningTimeout, dueAt, finished = false;

function send(action, data = {}) {
  const id = nonce();
  pending = {action, id, revision};
  message("setComponentValue", {value:{id, action, access:session?.access, ...data}});
}

// Streamlit retains the latest render arguments. Request them again if the
// one-time reply was missed, without submitting another frame or attempt.
function waitForVerification(request, remaining = 9) {
  setTimeout(() => {
    if (pending !== request) return;
    const context = {userId: setup.student_id, eventId: request.id};
    if (remaining === 1) {
      console.error("exam_verification_timeout", context);
      pending = null;
      failure("verify", "No verification reply reached this browser. Check your connection and retry setup. An existing attempt keeps its original timer.");
      return;
    }
    console.info("exam_verification_refresh", context);
    write("status", "Waiting for the verification result. Keep your face in view…");
    message("componentReady", {apiVersion:1});
    waitForVerification(request, remaining - 1);
  }, 5000);
}

const monitor = createMonitor({
  verify: frame => {
    send("verify", {frame});
    waitForVerification(pending);
    console.info("exam_face_capture_submitted", {
      userId: String(setup.student_id),
      eventId: pending.id,
      framePresent: Boolean(frame),
      sessionBefore: {verified: false, exam: false}
    });
  },
  interrupted: reason => {
    if (!session) interruptedBeforeOpen = reason;
    else finish("cancelled", reason);
  },
  warn: (count, reason) => {
    write("strike-text", count + "/3 warnings");
    byId("strikes").classList.replace("green", "warn");
    write("warning", "Warning " + count + " of 3 · " + reason);
    show("warning", true);
    clearTimeout(warningTimeout);
    warningTimeout = setTimeout(() => show("warning", false), 6000);
  },
});

function labelledButton(label, index) {
  const button = document.createElement("button");
  button.type = "button";
  button.textContent = label;
  button.addEventListener("click", () => navigate(index));
  return button;
}

function answered(answer) {
  return Number.isInteger(answer.answer) || Boolean(String(answer.answer ?? "").trim());
}

function updateNavigator() {
  const count = answers.filter(answered).length;
  write("position", count + " of " + answers.length + " answered");
  byId("answered").max = answers.length;
  byId("answered").value = count;
  const flag = byId("flag");
  const marked = answers[current].marked_for_review;
  flag.setAttribute("aria-pressed", String(marked));
  flag.querySelector("span").textContent = marked ? "Flagged" : "Flag for review";
  Array.from(byId("grid").children).forEach((item, i) => {
    const hasAnswer = answered(answers[i]), flagged = answers[i].marked_for_review;
    item.className = [hasAnswer ? "done" : "", flagged ? "flagged" : "", i === current ? "current" : ""].join(" ");
    item.setAttribute("aria-current", i === current ? "step" : "false");
    item.setAttribute("aria-label", "Question " + (i + 1) + (hasAnswer ? ", answered" : ", unanswered") + (flagged ? ", flagged" : ""));
  });
}

function changed() {
  revision++;
  updateNavigator();
  write("save", "Saving…");
  clearTimeout(saveTimeout);
  saveTimeout = setTimeout(flush, 650);
}

function flush() {
  if (pending || finished || !session) return;
  if (endRequest) {
    send(endRequest.action, {answers, reason:endRequest.reason});
  } else if (saved < revision) {
    write("save", "Saving…");
    send("save", {answers});
  }
}

function renderQuestion() {
  const question = session.questions[current];
  const response = answers[current];
  const points = question.max_marks;
  const theory = question.type === "theory";
  write("counter", "Question " + (current + 1) + " of " + answers.length);
  const details = [theory ? "Written response" : "Choose one answer", points + (points === 1 ? " point" : " points")];
  if (!theory && question.negative_marks > 0) details.push("−" + question.negative_marks + " for an incorrect answer");
  write("details", details.join("  ·  "));
  write("question", question.question);
  const box = byId("answers");
  box.replaceChildren();
  show("words", theory);
  if (theory) {
    box.setAttribute("role", "group");
    const area = document.createElement("textarea");
    area.value = response.answer || "";
    area.maxLength = 12000;
    area.placeholder = "Write your answer here…";
    area.setAttribute("aria-labelledby", "question");
    area.setAttribute("aria-describedby", "words");
    const count = () => {
      const words = area.value.trim().split(/\s+/).filter(Boolean).length;
      const limit = question.word_limit;
      const excess = Boolean(limit && words > limit);
      byId("words").classList.toggle("excess", excess);
      write("words", words + (limit ? " / " + limit : "") + " words" +
        (excess ? " · Only the first " + limit + " words will be saved." : ""));
    };
    area.addEventListener("input", () => { response.answer = area.value; count(); changed(); });
    box.append(area);
    count();
  } else {
    box.setAttribute("role", "radiogroup");
    question.options.forEach((text, index) => {
      const label = document.createElement("label");
      label.className = "choice";
      const input = document.createElement("input");
      input.type = "radio";
      input.name = "choice-" + current;
      input.checked = response.answer === index;
      input.addEventListener("change", () => {
        if (input.checked) { response.answer = index; changed(); }
      });
      const letter = document.createElement("i");
      letter.textContent = String.fromCharCode(65 + index);
      const option = document.createElement("span");
      option.textContent = text;
      label.append(input, letter, option);
      box.append(label);
    });
  }
  byId("previous").disabled = current === 0;
  write("next-label", current === answers.length - 1 ? "Review & submit" : "Save & next");
  updateNavigator();
  const grid = byId("grid");
  const item = grid.children[current];
  if (item.offsetTop < grid.scrollTop || item.offsetTop + item.offsetHeight > grid.scrollTop + grid.clientHeight) {
    grid.scrollTop = item.offsetTop - (grid.clientHeight - item.offsetHeight) / 2;
  }
  byId("question").focus({preventScroll:true});
}

function navigate(index) {
  if (index < 0 || index >= answers.length || endRequest) return;
  flush();
  current = index;
  renderQuestion();
  window.scrollTo({top:0, behavior:"instant"});
}

function confirmSubmission() {
  flush();
  const remaining = answers.filter(a => !answered(a)).length;
  const flagged = answers.filter(a => a.marked_for_review).length;
  write("total-done", answers.length - remaining);
  write("total-blank", remaining);
  write("total-flagged", flagged);
  byId("confirm").showModal();
}

function tick() {
  const remaining = Math.max(0, Math.ceil((dueAt - Date.now()) / 1000));
  write("time", String(Math.floor(remaining / 60)).padStart(2, "0") + ":" + String(remaining % 60).padStart(2, "0"));
  byId("time").parentElement.classList.toggle("urgent", remaining <= 60);
  if (!remaining && !endRequest) finish("expired");
}

function openExam(reply) {
  const verificationAccepted = reply.verified === true || reply.verified === "true";
  const matchedFaceId = reply.matched_face_id == null ? null : String(reply.matched_face_id).trim();
  const userId = String(setup.student_id).trim();
  console.info("exam_verification_reply", {
    userId,
    matchedFaceId,
    verified: reply.verified,
    distance: reply.match_distance,
    threshold: reply.match_threshold,
    status: reply.status
  });
  if (!verificationAccepted || !matchedFaceId || matchedFaceId !== userId) {
    console.error("exam_verification_rejected", {userId, matchedFaceId, verificationAccepted});
    failure("verify", "The server could not confirm your face. Please try again.");
    return;
  }
  session = reply;
  answers = reply.answers;
  if (interruptedBeforeOpen || !monitor.activate()) {
    finish("cancelled", interruptedBeforeOpen || "Verification interrupted");
    return;
  }
  write("student", setup.student_name);
  write("course", reply.course_code);
  write("exam-title", reply.title);
  byId("exam-title").title = reply.title;
  const preview = byId("preview");
  byId("thumbnail").append(preview);
  preview.play().catch(() => finish("cancelled", "Camera playback stopped"));
  byId("grid").replaceChildren(...answers.map((_, i) => labelledButton(String(i + 1), i)));
  show("entry", false);
  show("exam", true);
  renderQuestion();
  window.scrollTo(0, 0);
  // Keep the display aligned with the server even when the device clock is wrong.
  dueAt = Date.now() + (Date.parse(reply.ends_at) - Date.parse(reply.server_time));
  // Replace the one-time frame in the component value as soon as the server responds.
  send("opened");
  clockInterval = setInterval(tick, 1000);
  tick();
  console.info("exam_dashboard_opened", {
    userId, matchedFaceId, verified: verificationAccepted,
    cameraActive: preview.srcObject?.getVideoTracks().some(track => track.readyState === "live"),
    sessionAfter: {exam: !byId("exam").hidden, timer: Boolean(clockInterval)}
  });
}

function finish(action, reason = "") {
  if (finished) return;
  if (endRequest) {
    if (action === "cancelled") endRequest = {action, reason};
    return;
  }
  byId("confirm").close();
  clearTimeout(saveTimeout);
  endRequest = {action, reason};
  byId("exam").inert = true;
  write("progress", action === "submitted" ? "Submitting your answers…" : "Closing the exam…");
  show("busy", true);
  flush();
}

function receipt(reply) {
  const outcome = reply.outcome;
  const submitted = outcome === "submitted";
  if (!finished) {
    finished = true;
    clearInterval(clockInterval);
    clearTimeout(saveTimeout);
    clearTimeout(warningTimeout);
    monitor.stop();
    show("busy", false);
    show("entry", false);
    show("exam", false);
    show("receipt", true);
    write("outcome", submitted ? "Exam submitted" : outcome === "expired" ? "Time is up" : "Exam cancelled");
    write("message", submitted ? "Your answers are locked. Your teacher will publish the results in Student Space."
      : outcome === "expired" ? "The deadline for this attempt has passed." : endRequest?.reason || "Monitoring was interrupted.");
    byId("outcome").focus();
    byId("return").disabled = true;
    send("stopped");
  } else {
    if (reply.manual_review) write("message", "Your submission was saved for teacher review.");
    byId("return").disabled = false;
  }
}

function failure(action, explanation) {
  if (action === "verify") {
    interruptedBeforeOpen = null;
    monitor.retry(explanation);
    send("clear");
    return;
  }
  if (action === "stopped") { byId("return").disabled = false; return; }
  if (action === "save" && endRequest) { flush(); return; }
  if (endRequest?.action === "cancelled" || action === "expired") {
    write("progress", "Could not close the exam. Retrying…");
    setTimeout(flush, 2500);
    return;
  }
  show("busy", false);
  endRequest = null;
  byId("exam").inert = false;
  write("save", "Not saved");
  write("problem", explanation);
  show("save-failed", true);
}

function render(args) {
  if (!setup) {
    setup = args;
    console.info("exam_component_ready", {
      userId: String(args.student_id),
      sessionBefore: {setup: false, exam: false}
    });
    write("entry-title", args.title);
    write("identity-name", args.student_name);
    write("duration", args.duration + " minutes");
    if (args.resuming) {
      write("timing", "Your original timer continues during verification. Your saved answers will be restored.");
      write("status", "Your timer is still running. Keep only your face in view to resume.");
    }
    byId("start").disabled = false;
  }
  const reply = args.reply;
  if (!reply) return;
  if (reply.status === "finished" && !finished) { pending = null; receipt(reply); return; }
  if (!pending || args.reply_id !== pending.id) {
    if (pending?.action === "verify") console.warn("exam_ignored_reply", {
      userId: setup.student_id, expected: pending.id, received: args.reply_id, status: reply.status
    });
    return;
  }
  const {action, revision:sentRevision} = pending;
  pending = null;
  if (reply.status === "finished") receipt(reply);
  else if (reply.status === "error") failure(action, reply.message);
  else if (reply.status === "open" && action === "verify") openExam(reply);
  else if (action === "verify") failure(action, "Unexpected verification response. Please retry setup.");
  else {
    // A replayed verification reply may carry an older server timestamp.
    if (action === "opened" && reply.status === "ready" && reply.server_time) {
      dueAt = Date.now() + (Date.parse(session.ends_at) - Date.parse(reply.server_time));
      tick();
    }
    if (reply.status === "saved") {
      saved = sentRevision;
      show("save-failed", false);
      if (revision === saved) write("save", "Saved");
    }
    flush();
  }
}

byId("previous").onclick = () => navigate(current - 1);
byId("jump").onclick = () => {
  const item = byId("grid").children[current];
  item.focus({preventScroll:true});
  item.scrollIntoView({block:"center"});
};
byId("next").onclick = () => current + 1 === answers.length ? confirmSubmission() : navigate(current + 1);
byId("flag").onclick = () => { answers[current].marked_for_review = !answers[current].marked_for_review; changed(); };
byId("submit").onclick = confirmSubmission;
byId("review").onclick = () => byId("confirm").close();
byId("finish").onclick = () => finish("submitted");
byId("retry-save").onclick = flush;
byId("return").onclick = byId("back").onclick = () => { monitor.stop(); send("back"); };

window.addEventListener("message", event => {
  if (event.source === window.parent && event.origin === window.location.origin && event.data?.type === "streamlit:render") {
    render(event.data.args || {});
  }
});
message("componentReady", {apiVersion:1});
message("setFrameHeight", {height:window.innerHeight});
