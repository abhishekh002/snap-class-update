// Keep Streamlit controls focusable while the rerun replaces their contents.
(() => {
  const owner = document.currentScript;
  const actions = [
    '[data-testid="stFormSubmitButton"] button',
    '.st-key-nx_auth_fields button[kind="primary"]',
    '.st-key-nx_register_fields button[kind="primary"]',
    '[data-testid="stDialog"] .stButton button[kind="primary"]',
    '[class*="st-key-save_"] button',
    '[class*="st-key-publish_live_test_"] button',
    '[class*="_publish_results"] button',
  ].join(",");

  function guard(event) {
    const button = event.target.closest?.(actions);
    if (!button || button.disabled) return;
    if (button.hasAttribute("data-nx-pending")) {
      event.preventDefault();
      event.stopImmediatePropagation();
      return;
    }
    button.setAttribute("data-nx-pending", "");
    button.setAttribute("aria-busy", "true");
    const release = () => {
      // Streamlit can redraw the button before the save finishes.
      const running = document.querySelector(
        '[data-testid="stApp"]:is([data-test-script-state="running"],[data-test-script-state="rerunRequested"])'
      );
      if (button.isConnected && (running || button.closest('[data-stale="true"]'))) {
        setTimeout(release, 200);
        return;
      }
      button.removeAttribute("data-nx-pending");
      button.removeAttribute("aria-busy");
    };
    setTimeout(release, 700);
  }

  function guardEnter(event) {
    if (event.key !== "Enter" || event.isComposing) return;
    const form = event.target.closest?.('[data-testid="stForm"]');
    if (form?.querySelector("button[data-nx-pending]")) {
      event.preventDefault();
      event.stopImmediatePropagation();
    }
  }

  document.addEventListener("click", guard, true);
  document.addEventListener("keydown", guardEnter, true);
  const cleanup = new MutationObserver(() => {
    if (owner.isConnected) return;
    document.removeEventListener("click", guard, true);
    document.removeEventListener("keydown", guardEnter, true);
    cleanup.disconnect();
  });
  cleanup.observe(document.body, {childList:true, subtree:true});
})();
