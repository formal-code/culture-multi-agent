(() => {
  // View-only scroll navigation: no network, widget events or Python callbacks.
  const KEY = '__shandongStudioNavigation';
  if (window[KEY]) window[KEY].destroy();
  let sections = [];
  let links = [];
  let scroller = null;
  let frame = 0;
  let destroyed = false;
  const ids = ['create', 'progress', 'script', 'platforms', 'analysis'];
  const isDocument = () => !scroller || scroller === document.scrollingElement;
  function active(id) {
    links.forEach(link => {
      const selected = link.dataset.uiSection === id;
      link.classList.toggle('active', selected);
      if (selected) link.setAttribute('aria-current', 'location');
      else link.removeAttribute('aria-current');
    });
  }
  function detectScroller(element) {
    let ancestor = element && element.parentElement;
    while (ancestor && ancestor !== document.body) {
      const overflow = getComputedStyle(ancestor).overflowY;
      if (/(auto|scroll)/.test(overflow) && ancestor.scrollHeight > ancestor.clientHeight + 2) return ancestor;
      ancestor = ancestor.parentElement;
    }
    return document.scrollingElement;
  }
  function update() {
    frame = 0;
    if (destroyed) return;
    sections = ids.map(id => ({id, node: document.getElementById('section-' + id)})).filter(row => row.node);
    links = Array.from(document.querySelectorAll('.ui-nav-link[data-ui-section]'));
    if (!sections.length || !links.length) return;
    const next = detectScroller(sections[0].node);
    if (next !== scroller) {
      if (scroller && scroller !== document.scrollingElement) scroller.removeEventListener('scroll', schedule);
      scroller = next;
      if (!isDocument()) scroller.addEventListener('scroll', schedule, {passive: true});
    }
    const bounds = isDocument() ? {top: 0, height: window.innerHeight} : scroller.getBoundingClientRect();
    const threshold = bounds.top + Math.min(170, bounds.height * .24);
    let current = sections[0].id;
    sections.forEach(section => {
      if (section.node.getBoundingClientRect().top <= threshold) current = section.id;
    });
    const scrollTop = isDocument() ? window.scrollY : scroller.scrollTop;
    const height = isDocument() ? window.innerHeight : scroller.clientHeight;
    if (scroller.scrollHeight > height + 20 && scrollTop + height >= scroller.scrollHeight - 5) current = sections[sections.length - 1].id;
    active(current);
  }
  function schedule() { if (!frame && !destroyed) frame = requestAnimationFrame(update); }
  function click(event) {
    const link = event.target.closest && event.target.closest('.ui-nav-link[data-ui-section]');
    if (!link || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey || event.button !== 0) return;
    const target = document.getElementById('section-' + link.dataset.uiSection);
    if (!target) return;
    event.preventDefault();
    const root = detectScroller(target);
    const offset = root === document.scrollingElement ? 0 : root.getBoundingClientRect().top;
    const currentTop = root === document.scrollingElement ? window.scrollY : root.scrollTop;
    const top = Math.max(0, target.getBoundingClientRect().top - offset + currentTop - 82);
    const behavior = matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth';
    if (root === document.scrollingElement) window.scrollTo({top, behavior});
    else root.scrollTo({top, behavior});
    active(link.dataset.uiSection);
  }
  const mutation = new MutationObserver(schedule);
  mutation.observe(document.body, {childList: true, subtree: true});
  const resize = new ResizeObserver(schedule);
  resize.observe(document.body);
  const main = document.querySelector('[data-testid="stMainBlockContainer"]');
  if (main) resize.observe(main);
  document.addEventListener('click', click, true);
  window.addEventListener('scroll', schedule, {passive: true});
  window.addEventListener('resize', schedule, {passive: true});
  window[KEY] = {destroy() {
    destroyed = true;
    mutation.disconnect(); resize.disconnect();
    cancelAnimationFrame(frame);
    document.removeEventListener('click', click, true);
    window.removeEventListener('scroll', schedule);
    window.removeEventListener('resize', schedule);
    if (scroller) scroller.removeEventListener('scroll', schedule);
  }};
  schedule();
})();
