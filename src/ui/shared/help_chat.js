export default function ({parentElement, data, setTriggerValue}) {
    const root = parentElement.querySelector(".corner");
    const panel = root.querySelector("#help-panel");
    const launcher = root.querySelector(".launcher");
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
    form.onsubmit = event => {
        event.preventDefault();
        const question = input.value.trim();
        if (!question || send.disabled) return;
        input.value = "";
        input.focus({preventScroll: true});
        message("question", question);
        send.disabled = true;
        message("answer", "Thinking…");
        log.scrollTop = log.scrollHeight;
        setTriggerValue("question", question);
    };

    send.disabled = false;
    history.replaceChildren();
    for (const turn of data.turns) {
        message("question", turn.question);
        const reply = message("answer", turn.answer);
        if (turn.via === "offline") {
            const notice = document.createElement("small");
            notice.textContent = "Offline help";
            reply.prepend(notice);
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
