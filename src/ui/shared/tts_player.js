// A single answer owns playback. A rerender may deliver a clip after Stop.
export default function ({parentElement, data, setTriggerValue}) {
    const button = parentElement.querySelector("button");
    const status = parentElement.querySelector('[role="status"]');
    if (!button.player) button.player = makePlayer(button, status, data);
    const player = button.player;
    player.request = setTriggerValue;
    if (data.clip) player.receive(data.clip);
    document.addEventListener("snapclass-stop-speech", player.stop);
    window.addEventListener("pagehide", player.stop);
    return () => {
        document.removeEventListener("snapclass-stop-speech", player.stop);
        window.removeEventListener("pagehide", player.stop);
        // Streamlit also runs cleanup when the same control receives fresh data.
        queueMicrotask(() => { if (!button.isConnected) player.stop(); });
    };
}

function makePlayer(button, status, {chunks, studio, offline, preferClip}) {
    const synth = window.speechSynthesis;
    const idle = studio ? "Listen" : "▶ Play";
    let active = false, index = 0, utterance, audio, pending, timer;
    let queued = null;
    let useClips = offline && preferClip;
    button.classList.toggle("studio", studio);
    button.disabled = !chunks.length;

    function show(label, message, error = false) {
        button.textContent = label;
        button.title = status.textContent = message;
        button.setAttribute("aria-pressed", String(active));
        button.toggleAttribute("data-error", error);
    }

    function stop(message = "Stopped.") {
        if (!active) return;
        active = false;
        pending = null;
        queued = null;
        clearTimeout(timer);
        if (utterance) {
            utterance = null;
            synth.cancel();
        }
        if (audio) {
            audio.pause();
            audio = null;
        }
        show(idle, message);
    }

    function fail(label, message) {
        stop();
        show(label, message, true);
    }

    function useOffline(start = index) {
        if (!offline) {
            fail("No voice", "No working voice. Check your browser speech settings and retry.");
            return;
        }
        useClips = true;
        if (!audio) show("Loading", "Preparing audio. Press again to stop.");
        if (pending) return;
        pending = Date.now();
        timer = setTimeout(() => {
            pending = null;
            if (!audio) fail("Retry", "Audio took too long. Try again.");
        }, 30000);
        player.request("request", {start, token:pending});
    }

    function receive(clip) {
        if (!active || clip.token !== pending) return;
        clearTimeout(timer);
        pending = null;
        if (audio) {
            queued = clip;
            return;
        }
        playClip(clip);
    }

    function playClip(clip) {
        if (!clip.wav) {
            // Try the browser once if the Windows voice cannot start.
            if (preferClip && synth && window.SpeechSynthesisUtterance) {
                offline = useClips = false;
                next();
                return;
            }
            fail("Retry", "Could not create audio. Press to retry.");
            return;
        }
        const track = audio = new Audio("data:audio/wav;base64," + clip.wav);
        track.volume = 1;
        // Prepare just one passage ahead, only after playback actually starts.
        if (studio && clip.end < chunks.length) {
            track.addEventListener("playing", () => {
                if (track === audio) useOffline(clip.end);
            }, {once:true});
        }
        track.onended = () => {
            if (track !== audio) return;
            audio = null;
            index = clip.end;
            if (queued) {
                const ready = queued;
                queued = null;
                playClip(ready);
            } else next();
        };
        track.onerror = () => {
            if (track === audio) fail("Retry", "Audio could not be played. Press to retry.");
        };
        playTrack();
    }

    function playTrack() {
        const track = audio;
        show("Stop", "Speaking. Press to stop.");
        track.play().catch(error => {
            if (track !== audio) return;
            if (error.name === "NotAllowedError") {
                show("Play", "Audio ready. Press Play to allow sound.");
                button.setAttribute("aria-pressed", "false");
            } else fail("Retry", "Check your sound settings and try again.");
        });
    }

    function next() {
        if (!active) return;
        if (index >= chunks.length) return stop("Finished.");
        if (useClips || !synth || !window.SpeechSynthesisUtterance) return useOffline();
        const voices = synth.getVoices();
        if (offline && !voices.length) return useOffline();
        const line = utterance = new SpeechSynthesisUtterance(chunks[index]);
        line.volume = 1;
        line.rate = 0.94;
        // Web Speech exposes names and locales but no gender field.
        const femaleVoices = studio ? voices.filter(v => /^en\b/i.test(v.lang) &&
            /\b(Zira|Samantha|Ava|Aria|Jenny|Hazel|Karen|Serena|Sonia|Neerja|Salli|Female)\b/i.test(v.name)) : [];
        const female = femaleVoices.find(v => v.localService && /\b(natural|enhanced|premium)\b/i.test(v.name))
            || femaleVoices[0];
        const preferred = female || voices.find(v => v.default && v.localService);
        if (preferred) line.voice = preferred;
        line.onstart = () => {
            if (utterance === line) clearTimeout(timer);
        };
        line.onend = () => {
            if (utterance !== line) return;
            clearTimeout(timer);
            utterance = null;
            index++;
            next();
        };
        line.onerror = event => {
            if (utterance !== line) return;
            clearTimeout(timer);
            utterance = null;
            if (["canceled", "interrupted"].includes(event.error)) stop();
            else useOffline();
        };
        timer = setTimeout(() => {
            if (utterance !== line) return;
            utterance = null;
            synth.cancel();
            useOffline();
        }, 7000);
        try {
            if (synth.paused) synth.resume();
            show("Stop", "Speaking. Press to stop.");
            synth.speak(line);
        } catch {
            line.onerror({});
        }
    }

    const player = {receive, stop: () => stop()};
    button.onclick = () => {
        if (audio && audio.paused && active) return playTrack();
        if (active) return stop();
        document.dispatchEvent(new Event("snapclass-stop-speech"));
        index = 0;
        active = true;
        next();
    };
    show(chunks.length ? idle : "No text", chunks.length ? "Read aloud" : "No readable text.");
    return player;
}
