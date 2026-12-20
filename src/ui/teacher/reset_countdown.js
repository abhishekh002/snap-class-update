export default function({parentElement, data, setTriggerValue}) {
    const label = parentElement.querySelector('[role="timer"]');
    const end = performance.now() + data.remainingMs;
    let timeout;
    function tick() {
        const ms = end - performance.now();
        if (ms <= 0) {
            label.textContent = '00:00';
            setTriggerValue('elapsed', true);
            return;
        }
        const seconds = Math.ceil(ms / 1000);
        label.textContent = seconds === 60 ? '01:00' : '00:' + String(seconds).padStart(2, '0');
        timeout = setTimeout(tick, ms - (seconds - 1) * 1000);
    }
    tick();
    return () => clearTimeout(timeout);
}
