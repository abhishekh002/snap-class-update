(() => {
  const controller = document.currentScript;
  const content = controller?.closest('[data-testid="stMainBlockContainer"]');
  const main = content?.closest('[data-testid="stMain"]');
  if (!main) return;

  // Streamlit reuses this scroll panel across pages and on widget reruns.
  const view = controller.dataset.view;
  if (main.dataset.sunsetView !== view) {
    main.dataset.sunsetView = view;
    main.scrollTop = 0;
  }
  const reduced = matchMedia('(prefers-reduced-motion: reduce), (update: slow), (forced-colors: active)');
  const limited = navigator.connection?.saveData || navigator.hardwareConcurrency <= 2
    || navigator.deviceMemory <= 2 || !CSS.supports('color', 'color-mix(in srgb, black, white)');
  let frame = 0;
  let previous = -1;
  let dialog = null;

  function fade(progress, start, end) {
    const x = Math.min(1, Math.max(0, (progress - start) / (end - start)));
    return x * x * (3 - 2 * x);
  }

  function paint(progress) {
    if (progress === previous) return;
    previous = progress;
    content.style.setProperty('--descent', progress * (.6 + .4 * progress));
    content.style.setProperty('--drift', fade(progress, .29, .61));
    const gold = 100 * fade(progress, .03, .57) + '%';
    const dusk = 100 * fade(progress, .56, 1) + '%';
    for (const panel of [content, dialog]) {
      if (!panel) continue;
      panel.style.setProperty('--gold', gold);
      panel.style.setProperty('--dusk', dusk);
    }
  }

  function requestPaint() {
    if (frame) return;
    frame = requestAnimationFrame(() => {
      frame = 0;
      const scroller = dialog && dialog.scrollHeight > dialog.clientHeight ? dialog : main;
      const distance = scroller.scrollHeight - scroller.clientHeight;
      paint(distance > 0 ? Math.min(1, Math.max(0, scroller.scrollTop / distance)) : 0);
    });
  }

  const sizes = new ResizeObserver(requestPaint);
  function stop() {
    sizes.disconnect();
    main.removeEventListener('scroll', requestPaint);
    dialog?.removeEventListener('scroll', requestPaint);
    cancelAnimationFrame(frame);
    frame = 0;
  }

  function configure() {
    stop();
    const animated = !reduced.matches && !limited;
    content.toggleAttribute('data-sunset-scroll', animated);
    if (!animated) {
      paint(.22);
      return;
    }
    main.addEventListener('scroll', requestPaint, {passive: true});
    sizes.observe(main);
    sizes.observe(content);
    if (dialog) {
      dialog.addEventListener('scroll', requestPaint, {passive: true});
      sizes.observe(dialog);
      if (dialog.firstElementChild) sizes.observe(dialog.firstElementChild);
    }
    requestPaint();
  }

  // Dialogs live outside the main panel. Closing one restores the page's sky.
  function watchDialog() {
    const next = document.querySelector('[data-testid="stDialog"]');
    if (dialog === next) return;
    stop();
    dialog = next;
    previous = -1;
    configure();
  }
  const dialogs = new MutationObserver(watchDialog);
  dialogs.observe(document.body, {childList: true});

  const removal = new MutationObserver(() => {
    if (controller.isConnected) return;
    stop();
    reduced.removeEventListener('change', configure);
    dialogs.disconnect();
    removal.disconnect();
  });
  removal.observe(main, {childList: true, subtree: true});
  reduced.addEventListener('change', configure);
  dialog = document.querySelector('[data-testid="stDialog"]');
  configure();
})();
