export default function ({parentElement, data, setTriggerValue}) {
    const root = parentElement.querySelector(".corner");
    const panel = root.querySelector("#help-panel");
    const launcher = root.querySelector(".launcher");
    const telegram = panel.querySelector(".telegram");
    const form = root.querySelector("form");
    const input = form.querySelector("input");
    const send = form.querySelector("button");
    const log = panel.querySelector(".messages");
    const history = log.querySelector(".history");

    function toggle(open) {
        panel.hidden = !open;
        launcher.setAttribute("aria-expanded", String(open));
        if (open) log.scrollTop = log.scrollHeight;
        (open ? input : launcher).focus({preventScroll: true});
    }
    launcher.onclick = () => toggle(panel.hidden);
    panel.querySelector(".close").onclick = () => toggle(false);
    telegram.onclick = () => {
        toggle(false);
        setTriggerValue("telegram", true);
    };
    root.onkeydown = event => {
        if (event.key === "Escape" && !panel.hidden) {
            event.stopPropagation();
            toggle(false);
        }
    };

    function message(kind, text) {
        const bubble = document.createElement("div");
        bubble.className = kind;
        bubble.textContent = text;
        history.append(bubble);
        return bubble;
    }
    function requestAnswer(question, previousReply) {
        if (send.disabled) return;
        send.disabled = telegram.disabled = true;
        form.setAttribute("aria-busy", "true");
        history.querySelector(".retry")?.remove();
        if (previousReply) {
            previousReply.replaceChildren("Thinking…");
        } else {
            message("question", question);
            message("answer", "Thinking…");
        }
        input.focus({preventScroll: true});
        log.scrollTop = log.scrollHeight;
        setTriggerValue("question", question);
    }
    form.onsubmit = event => {
        event.preventDefault();
        const question = input.value.trim();
        if (!question || send.disabled) return;
        input.value = "";
        requestAnswer(question);
    };

    send.disabled = telegram.disabled = false;
    form.removeAttribute("aria-busy");
    history.replaceChildren();
    for (const turn of data.turns) {
        message("question", turn.question);
        const reply = message("answer", turn.answer);
        if (turn.via === "offline") {
            const notice = document.createElement("small");
            notice.textContent = turn.status || "Live chat unavailable";
            reply.prepend(notice);
            if (turn === data.turns.at(-1)) {
                const retry = document.createElement("button");
                retry.type = "button";
                retry.className = "retry";
                retry.textContent = "Retry live chat";
                retry.onclick = () => requestAnswer(turn.question, reply);
                reply.append(retry);
            }
        }
        if (turn.video) {
            const link = document.createElement("a");
            link.href = turn.video;
            link.target = "_blank";
            link.rel = "noopener noreferrer";
            link.textContent = "Watch tutorial";
            reply.append(link);
        }
    }
    log.scrollTop = log.scrollHeight;
}
