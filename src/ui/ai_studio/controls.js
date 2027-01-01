// Streamlit owns chat state and Markdown. These controls only send explicit user actions.
const paths = {
    panel: "M5 4h14a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2zM9 4v16",
    plus: "M5 12h14M12 5v14",
    search: "M18 10.5a7.5 7.5 0 1 1-15 0 7.5 7.5 0 1 1 15 0ZM16 16l5 5",
    chat: "M9 20l-6 2 2-6a9 9 0 1 1 4 4Z",
    save: "M5 21V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2v16l-7-4z",
    book: "M12 6Q8 3 2 5v14q6-2 10 1 4-3 10-1V5q-6-2-10 1v14",
    back: "M19 12H5m6-6-6 6 6 6",
    more: "M5 12h.1M12 12h.1M19 12h.1",
    attach: "m20 11-8.8 8.8a5.5 5.5 0 0 1-7.8-7.8l9-9a4 4 0 1 1 5.6 5.6l-9 9a2 2 0 1 1-2.8-2.8L15 6",
    mic: "M9 5a3 3 0 0 1 6 0v7a3 3 0 0 1-6 0V5ZM5 11v1a7 7 0 0 0 14 0v-1M12 19v3",
    send: "M12 20V4M5 11l7-7 7 7",
    down: "m6 9 6 6 6-6",
    close: "m6 6 12 12M18 6 6 18",
    bulb: "M9 17v-1.5c0-1.9-4-3.2-4-7A7 7 0 0 1 19 9c0 3.4-4 4.6-4 6.5V17zM10 21h4M12 17v-6m-2-2 2 2 2-2",
    note: "M7 3h8l4 4v12a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2ZM14 3v5h5M9 12h6M9 16h4",
    solve: "M4 7h6M7 4v6m7-3h6M5 15l4 4m-4 0 4-4m5 0h6m-6 4h6",
    cap: "M2 9l10-5 10 5-10 5zM6 11v6q6 4 12 0v-6m4-2v7",
    copy: "M10 8h9a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2h-9a2 2 0 0 1-2-2v-9a2 2 0 0 1 2-2ZM4 16a2 2 0 0 1-1-2V5a2 2 0 0 1 2-2h9a2 2 0 0 1 2 1",
    check: "m4 12 5 5L20 6",
    regenerate: "M3 11a9 9 0 0 1 15-6l3 3m0-5v5h-5M21 13a9 9 0 0 1-15 6l-3-3m0 5v-5h5",
    like: "M7 10l3-3 2-5q3 0 3 3l-1 4h5q3 0 2 3l-2 7q-.5 2-3 2H3V10h4v11",
    share: "M12 15V3m-5 5 5-5 5 5M5 11H3v8q0 2 2 2h14q2 0 2-2v-8h-2",
    spark: "m10 3 2.3 6.7L19 12l-6.7 2.3L10 21l-2.3-6.7L1 12l6.7-2.3zM19 2v6m-3-3h6",
};
const icon = name => `<svg aria-hidden="true" viewBox="0 0 24 24" class="sc-i sc-i-${name}"><path d="${paths[name === "dislike" ? "like" : name]}"/></svg>`;
const mark = `<svg class="sc-mark" viewBox="0 0 44 44" aria-hidden="true">
    <rect x="1" y="1" width="42" height="42" rx="13" fill="currentColor"/>
    <path d="m9 18 13-6 13 6-13 6-13-6Zm0 6 13 6 13-6" fill="none" stroke="white" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round"/>
    <path d="m32 5 1.25 3.6L37 10l-3.75 1.3L32 15l-1.3-3.7L27 10l3.7-1.4Z" fill="white"/>
</svg>`;
const button = (action, glyph, label, caption = "") =>
    `<button type="button" data-do="${action}" title="${label}" aria-label="${label}">${icon(glyph)}${caption}</button>`;

function notify(root, text) {
    const status = root.querySelector(".sc-status");
    status.textContent = text;
    clearTimeout(status.timer);
    status.timer = setTimeout(() => { status.textContent = ""; }, 3000);
}

function navigation(root, data, send, signal) {
    const mobile = matchMedia("(max-width: 800px)");
    if (!root.children.length) {
        root.innerHTML = `
        <div class="sc-shade"></div>
        <aside class="sc-sidebar" aria-label="Conversations" id="sc-sidebar">
          <div class="sc-brand">${mark}<strong>Nexusclass</strong>${button("collapse","panel","Close sidebar")}</div>
          <button class="sc-new" data-do="new">${icon("plus")} New chat</button>
          <label class="sc-search">${icon("search")}<input type="search" placeholder="Search chats" aria-label="Search conversations"></label>
          <nav aria-label="AI Learning Studio">
            ${button("recent","chat","AI Learning Studio","AI Learning Studio")}
            ${button("saved","save","Saved conversations","Saved chats")}
            ${button("notes","book","Saved notes","My notes")}
          </nav>
          <div class="sc-chats"></div>
          <div class="sc-profile"><b></b><div><strong></strong><small></small></div></div>
        </aside>
        <header class="sc-top">
           ${button("expand","panel","Open sidebar")}
           <span>AI Learning Studio</span>
           <div class="sc-top-actions">
            ${button("leave","back","Back to "+data.destination,data.destination)}
            ${button("save","save","Save conversation")}
            ${button("tools","more","Studio tools")}
           </div>
        </header>`;
    }
    const find = sel => root.querySelector(sel);
    const sidebar = find(".sc-sidebar");
    const opener = find('[data-do="expand"]');
    const query = find("input");
    const profile = find(".sc-profile");
    profile.querySelector("strong").textContent = data.name;
    profile.querySelector("b").textContent = [...data.name][0].toUpperCase();
    profile.querySelector("small").textContent = "Chats kept for this session";
    const current = data.chats.find(c => c.id === data.current);
    find('[data-do="notes"]').title = "My notes (" + data.notes + ") · This session";
    const save = find('[data-do="save"]');
    save.hidden = !current;
    save.setAttribute("aria-pressed", Boolean(current?.saved));
    save.title = current?.saved ? "Unsave conversation" : "Save conversation";
    save.setAttribute("aria-label", save.title);
    for (const control of root.querySelectorAll('[data-do="leave"],[data-do="tools"],[data-do="save"],[data-do="notes"],[data-do="new"]')) {
        control.disabled = data.busy;
    }
    function toggle(open, focus = true) {
        root.dataset.open = open;
        sidebar.inert = !open;
        opener.setAttribute("aria-controls", "sc-sidebar");
        opener.setAttribute("aria-expanded", open);
        if (focus) (open ? find('[data-do="collapse"]') : opener).focus();
    }
    toggle(mobile.matches ? root.dataset.open === "true" : root.dataset.open !== "false", false);
    mobile.addEventListener("change", () => toggle(!mobile.matches, false), {signal});
    function list() {
        const saved = root.dataset.filter === "saved";
        find('[data-do="recent"]').setAttribute("aria-current", !saved);
        find('[data-do="saved"]').setAttribute("aria-current", saved);
        const q = query.value.trim().toLowerCase();
        const rows = find(".sc-chats");
        rows.replaceChildren();
        let group;
        for (const chat of data.chats) {
            if ((saved && !chat.saved) || !chat.title.toLowerCase().includes(q)) continue;
            if (chat.group !== group) {
                group = chat.group;
                const label = document.createElement("h3");
                label.textContent = group;
                rows.append(label);
            }
            const row = document.createElement("button");
            row.dataset.id = chat.id;
            row.title = row.textContent = chat.title;
            row.disabled = data.busy;
            if (chat.id === data.current) row.setAttribute("aria-current", "true");
            rows.append(row);
        }
        if (!rows.children.length) {
            const label = document.createElement("h3");
            label.textContent = saved ? "Saved chats" : "Recent chats";
            const empty = document.createElement("p");
            empty.textContent = q ? "No matching chats." : saved ? "Use the bookmark to save a chat." : "Your chats will appear here.";
            rows.append(label, empty);
        }
    }
    query.oninput = list;
    list();
    root.onclick = event => {
        const control = event.target.closest("button");
        if (event.target.matches(".sc-shade")) return toggle(false);
        if (!control) return;
        const type = control.dataset.do;
        if (type === "collapse" || type === "expand") return toggle(type === "expand");
        if (type === "recent" || type === "saved") {
            root.dataset.filter = type;
            query.value = "";
            list();
            return;
        }
        if (data.busy) return;
        if (mobile.matches) toggle(false);
        if (type === "new") {
            query.value = "";
            root.dataset.filter = "recent";
        }
        send({type:type || "select", id:control.dataset.id});
    };
    root.onkeydown = event => {
        if (event.key === "Escape" && root.dataset.open === "true") toggle(false);
        if (!mobile.matches || sidebar.inert || event.key !== "Tab") return;
        const targets = sidebar.querySelectorAll("button,input");
        const start = targets[0], end = targets[targets.length-1];
        if (event.shiftKey && event.target === start) { event.preventDefault(); end.focus(); }
        if (!event.shiftKey && event.target === end) { event.preventDefault(); start.focus(); }
    };
}

const suggestions = [
    ["bulb", "Explain a Concept", "Understand", "Explain this concept in simple terms with an example: "],
    ["note", "Generate Study Notes", "Notes", "Create concise study notes with key points about "],
    ["solve", "Solve a Problem", "Understand", "Help me solve this problem step by step: "],
    ["cap", "Prepare for Exams", "Practice", "Quiz me with five exam questions on "],
];

function composer(root, data, send, signal, setTriggerValue) {
    if (!root.children.length) {
        root.innerHTML = `
        <div class="sc-welcome">
          ${mark}
          <h1>What would you like to learn today?</h1>
          <p>Your personal AI learning companion.</p>
        </div>
        <form class="sc-box">
          <div class="sc-mcp-settings" hidden>
            <span>Nexusclass MCP</span>
            <button type="button" data-do="reuse" hidden>Reuse text</button>
            <label><span class="sc-count-label">Points</span><input name="count" type="number" min="1" max="20" value="6" required></label>
            <label>Days<input name="days" type="number" min="1" max="60" value="7" required></label>
            <label>Min/day<input name="minutes" type="number" min="10" max="240" value="30" required></label>
          </div>
          <div class="sc-file">${icon("note")}<span></span>${button("detach","close","Remove attachment")}</div>
          <textarea aria-label="Message AI Learning Studio" rows="1" placeholder="Ask anything, or upload your study material..."></textarea>
          <div class="sc-row">
            ${button("plus","plus","Additional tools")}
            ${button("attach","attach","Upload study material")}
            <label class="sc-mode"><select aria-label="Study mode"></select>${icon("down")}</label>
            <button type="button" data-do="mcp" title="Use MCP study tools" aria-label="MCP study tools" aria-pressed="false">MCP</button>
            ${button("mic","mic","Dictate message")}
            <button type="submit" title="Send message" aria-label="Send message">${icon("send")}</button>
          </div>
          <div class="sc-menu" popover>
            ${button("course","book","Choose a course note","Choose a course note")}
            ${button("example","bulb","View example","View example")}
            ${button("tools","spark","Studio tools","Studio tools")}
          </div>
          <span class="sc-status" role="status"></span>
        </form>
        <div class="sc-suggestions">
            ${suggestions.map(([glyph,label],i)=>`<button data-suggest="${i}">${icon(glyph)}<span>${label}</span></button>`).join("")}
        </div>`;
    }
    const find = sel => root.querySelector(sel);
    const field = find("textarea"), submit = find('[type="submit"]');
    const plus = find('[data-do="plus"]'), menu = find(".sc-menu");
    const mode = find("select"), mic = find('[data-do="mic"]');
    const tool = data.mcpTool || "", local = Boolean(tool), plan = tool === "plan";
    const useFile = local && !plan && Boolean(data.source);
    const blocked = !plan && (data.error || (local && data.image));
    const switcher = find('[data-do="mcp"]');
    const settings = find(".sc-mcp-settings"), reuse = find('[data-do="reuse"]');
    const count = find('[name="count"]'), days = find('[name="days"]'), minutes = find('[name="minutes"]');
    const draftName = plan ? "plan" : local ? "material" : "online";
    root.drafts ??= {};
    if (root.draftName !== draftName) {
        if (root.draftName) root.drafts[root.draftName] = field.value;
        root.draftName = draftName;
        field.value = root.drafts[draftName] || "";
    }
    if (mode.dataset.local !== String(local)) {
        mode.dataset.local = String(local);
        mode.replaceChildren();
        const choices = local ? Object.entries(data.mcpTools) : data.modes.map(name => [name,name]);
        choices.forEach(([value,name]) => mode.add(new Option(name,value)));
        mode.setAttribute("aria-label", local ? "MCP tool" : "Study mode");
    }
    if (mode.dataset.server !== (tool || data.mode) || data.busy) mode.value = tool || data.mode;
    mode.dataset.server = tool || data.mode;
    let switching = false;
    const changeTool = value => {
        if (switching || data.busy || value === tool) return;
        switching = true;
        switcher.disabled = mode.disabled = submit.disabled = field.disabled = true;
        switcher.setAttribute("aria-busy", "true");
        switcher.textContent = "…";
        setTriggerValue("mcp_" + (value || "off"), true);
    };
    mode.onchange = () => local ? changeTool(mode.value) : send({type:"mode",mode:mode.value});
    switcher.setAttribute("aria-pressed", String(local));
    switcher.removeAttribute("aria-busy");
    switcher.textContent = local ? "MCP on" : "MCP";
    switcher.title = local ? "Switch back to online AI chat" : "Use MCP study tools";
    settings.hidden = !local;
    if (settings.dataset.tool !== tool) count.value = tool === "quiz" ? 5 : 6;
    settings.dataset.tool = tool;
    find(".sc-count-label").textContent = tool === "quiz" ? "Questions" : "Points";
    for (const input of [count,days,minutes]) {
        input.parentElement.hidden = input === count ? plan : !plan;
        input.disabled = data.busy || !local || input.parentElement.hidden;
    }
    find(".sc-welcome p").textContent = tool === "notes"
        ? "Paste a lesson to extract key points, or choose Quiz or Study plan below."
        : local ? "MCP runs on the Nexusclass server without an AI key." : "Your personal AI learning companion.";
    find(".sc-suggestions").hidden = local;
    field.placeholder = plan ? "Enter topics separated by commas, e.g. Motion, Forces, Energy"
        : tool === "notes" ? "Paste a lesson, attach a file, or type a question..."
        : local ? "Paste lesson text or attach a document..." : "Ask the online tutor, or upload your study material...";
    field.hidden = useFile;
    find('[data-do="attach"]').hidden = plan;
    mic.hidden = useFile;
    root.dataset.empty = data.empty;
    root.setAttribute("aria-busy",data.busy);
    find(".sc-file").hidden = !data.source || plan;
    find(".sc-file span").textContent = data.error || (local && data.image ? "MCP needs a text document" : data.source) || "";
    find('[data-do="course"]').hidden = !data.signedIn || plan;
    find('[data-do="example"]').hidden = local;
    root.querySelectorAll("button,select,textarea").forEach(el => el.disabled = data.busy);
    field.disabled = data.busy || Boolean(blocked) || useFile;
    function resize() {
        field.style.height = "auto";
        field.style.height = field.scrollHeight + "px";
        reuse.hidden = !local || plan || useFile || !root.lastLesson || Boolean(field.value);
        settings.querySelector("span").hidden = !reuse.hidden;
        submit.disabled = switching || data.busy || Boolean(blocked) || (!useFile && !field.value.trim());
    }
    field.oninput = resize;
    requestAnimationFrame(resize);
    window.addEventListener("resize",resize,{signal});
    function draft(value) {
        field.value = value;
        resize();
        field.focus();
        field.setSelectionRange(value.length,value.length);
    }
    field.onkeydown = e => {
        if (e.key !== "Enter" || e.shiftKey || e.isComposing || e.keyCode === 229) return;
        e.preventDefault();
        if (!submit.disabled) find("form").requestSubmit();
    };
    find("form").onsubmit = e => {
        e.preventDefault();
        if (submit.disabled) return;
        root.recognition?.abort();
        const text = useFile ? "" : field.value.trim();
        if (local) {
            if (text.length > 30000) return notify(root,"Please shorten the material to 30,000 characters.");
            if (plan) {
                const topics = text.split(/[,;\n]/).map(t => t.trim().toLowerCase()).filter(Boolean);
                if (!topics.length || topics.length > 40 || topics.some(t => t.length > 120))
                    return notify(root, "Enter 1–40 short topics, separated by commas.");
                if (new Set(topics).size > days.valueAsNumber * Math.floor(minutes.valueAsNumber / 10))
                    return notify(root,"Add days or minutes to allow ten minutes per topic.");
            } else if (!useFile) root.lastLesson = text;
            send({type:"mcp_run",text,tool,count:count.valueAsNumber,days:days.valueAsNumber,minutes:minutes.valueAsNumber});
        } else {
            send({type:"send",text,mode:mode.value});
        }
        if (!useFile) field.value = "";
        resize();
        submit.disabled = true;
    };
    function dictate() {
        if (root.recognition) return root.recognition.stop();
        const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
        if (!Recognition) return notify(root, "Dictation is unavailable here. Try your device keyboard’s microphone.");
        const speech = new Recognition();
        speech.lang = navigator.language;
        speech.onstart = () => {
            mic.setAttribute("aria-pressed","true");
            mic.title = "Stop dictation";
            notify(root,"Listening…");
        };
        speech.onresult = e => {
            draft((field.value ? field.value.trimEnd()+" " : "")+e.results[0][0].transcript);
            notify(root,"Review your message before sending.");
        };
        speech.onerror = e => {
            if (e.error !== "aborted") notify(root,e.error === "not-allowed" ? "Allow microphone access to dictate." : "Couldn’t hear you. Try again.");
        };
        speech.onend = () => {
            root.recognition = null;
            mic.setAttribute("aria-pressed","false");
            mic.title = "Dictate message";
        };
        try { speech.start(); root.recognition = speech; }
        catch { notify(root, "Microphone unavailable."); }
    }
    plus.setAttribute("aria-haspopup","true");
    menu.ontoggle = e => plus.setAttribute("aria-expanded",e.newState === "open");
    root.onclick = e => {
        const el = e.target.closest("button");
        if (!el || data.busy || switching || el.type === "submit") return;
        const {suggest,do:action} = el.dataset;
        if (suggest !== undefined) {
            const [, , choice, prompt] = suggestions[Number(suggest)];
            mode.value = choice;
            const previous = suggestions.find(([, , ,prefix]) => field.value.startsWith(prefix));
            const topic = previous ? field.value.slice(previous[3].length) : field.value;
            draft(prompt + (topic || (data.source ? "the attached material" : "")));
        } else if (action === "plus") {
            const r = plus.getBoundingClientRect();
            menu.style.left = Math.max(8, Math.min(innerWidth-245,r.left)) + "px";
            menu.style.bottom = Math.max(8, Math.min(innerHeight-156,innerHeight-r.top+6)) + "px";
            menu.togglePopover();
        } else if (action === "mcp") {
            root.recognition?.abort();
            changeTool(local ? "" : "notes");
        } else if (action === "reuse" && local && !plan && !useFile) {
            draft(root.lastLesson);
        } else if (action === "mic") {
            dictate();
        } else {
            menu.hidePopover();
            send({type:action});
        }
    };
    signal.addEventListener("abort", () => {
        queueMicrotask(() => { if (!root.isConnected) root.recognition?.abort(); });
    });
}

// Reveal the new answer without changing its Markdown, math, code or clipboard text.
function reveal(root) {
    if (root.revealed) return;
    root.revealed = true;
    if (!CSS.highlights || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const reply = root.closest('[class*="st-key-studio_answer_"]');
    const body = reply?.querySelector('[class*="st-key-studio_body_"]');
    if (!body) return;
    const walk = document.createTreeWalker(body,NodeFilter.SHOW_TEXT);
    const nodes = [];
    let length = 0;
    while (walk.nextNode()) {
        const node = walk.currentNode;
        if (node.length) nodes.push({node, start:length});
        length += node.length;
    }
    if (!length) return;
    const tail = document.createRange();
    tail.selectNodeContents(body);
    const hidden = new Highlight(tail);
    CSS.highlights.set("studio-pending", hidden);
    const start = performance.now(), duration = Math.min(1100, 12*length);
    let index = 0;
    function type(now) {
        if (CSS.highlights.get("studio-pending") !== hidden) return;
        const count = Math.floor(length * (now-start) / duration);
        while (index < nodes.length-1 && count >= nodes[index+1].start) index++;
        const {node,start:offset} = nodes[index];
        if (!node.isConnected || count >= length || count-offset > node.length) {
            CSS.highlights.delete("studio-pending");
            return;
        }
        tail.setStart(node,Math.max(0,count-offset));
        requestAnimationFrame(type);
    }
    requestAnimationFrame(type);
}

function actions(root, data, send) {
    if (!root.children.length) root.innerHTML = `
        ${button("copy","copy","Copy response")}
        ${button("regenerate","regenerate","Regenerate response")}
        ${button("like","like","Like response")}
        ${button("dislike","dislike","Dislike response")}
        ${button("note","note","Save to notes")}
        ${button("share","share","Share response")}
        <time></time><span class="sc-status" role="status"></span>`;
    if (data.fresh) reveal(root);
    root.querySelector("time").textContent = data.stamp;
    for (const action of ["like","dislike","note"]) {
        const control = root.querySelector(`[data-do="${action}"]`);
        control.setAttribute("aria-pressed", action === "note" ? data.saved : data.rating === action);
        if (action === "note") {
            control.title = data.saved ? "Remove from notes" : "Save to notes";
            control.setAttribute("aria-label",control.title);
        }
    }
    root.onclick = async e => {
        const control = e.target.closest("button");
        if (!control) return;
        const type = control.dataset.do;
        if (type !== "copy" && type !== "share") return send({type});
        try {
            if (type === "share" && navigator.share) {
                await navigator.share({title:"Nexusclass AI Learning Studio",text:data.text});
            } else {
                await navigator.clipboard.writeText(data.text);
                notify(root, type === "share" ? "Copied for sharing" : "Copied");
            }
        } catch (error) {
            if (error.name !== "AbortError") notify(root, "Select and copy the answer manually.");
        }
    };
}

export default function ({parentElement, data, setTriggerValue}) {
    const controller = new AbortController();
    let root = parentElement.querySelector(".sc-controls");
    if (!root) {
        root = document.createElement("div");
        root.className = "sc-controls sc-" + data.kind;
        parentElement.append(root);
    }
    const send = value => setTriggerValue("action",value);
    ({navigation,composer,actions})[data.kind](root, data, send, controller.signal, setTriggerValue);
    return () => controller.abort();
}
