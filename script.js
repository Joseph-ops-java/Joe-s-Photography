(function () {
  // Live Cork clock + date in the top bar
  function tick() {
    var now = new Date();
    var t = now.toLocaleTimeString('en-IE', { timeZone: 'Europe/Dublin', hour: '2-digit', minute: '2-digit' });
    var d = now.toLocaleDateString('en-IE', { timeZone: 'Europe/Dublin', day: '2-digit', month: '2-digit', year: 'numeric' }).replace(/\//g, '.');
    document.querySelectorAll('[data-clock]').forEach(function (el) { el.textContent = t; });
    document.querySelectorAll('[data-date]').forEach(function (el) { el.textContent = d; });
  }
  tick(); setInterval(tick, 15000);

  // Loader: once per visit
  var loader = document.querySelector('.loader');
  if (loader) {
    var seen = false;
    try { seen = sessionStorage.getItem('joe-loaded') === '1'; sessionStorage.setItem('joe-loaded', '1'); } catch (e) {}
    if (seen) loader.remove();
    else window.addEventListener('load', function () {
      setTimeout(function () { loader.classList.add('done'); setTimeout(function () { loader.remove(); }, 900); }, 700);
    });
  }

  // Index list: image follows the cursor
  var peek = document.querySelector('.peek-img');
  if (peek && window.matchMedia('(hover:hover)').matches) {
    var pimg = peek.querySelector('img'), pvid = peek.querySelector('video'), x = 0, y = 0, px = 0, py = 0, raf = null;
    function loop() { px += (x - px) * .18; py += (y - py) * .18; peek.style.transform = 'translate(' + (px + 24) + 'px,' + (py - 80) + 'px)'; raf = requestAnimationFrame(loop); }
    document.querySelectorAll('.work-list a').forEach(function (a) {
      a.addEventListener('mouseenter', function () {
        pimg.src = a.dataset.img; peek.classList.remove('vid');
        if (a.dataset.vid && pvid) {
          var soundOn = true; try { soundOn = localStorage.getItem('joe-sound-v2') !== 'off'; } catch (e) {}
          var active = navigator.userActivation ? navigator.userActivation.hasBeenActive : false;
          pvid.src = a.dataset.vid; pvid.muted = !(soundOn && active);
          pvid.play().then(function () { peek.classList.add('vid'); }).catch(function () {
            pvid.muted = true; pvid.play().then(function () { peek.classList.add('vid'); }).catch(function () {});
          });
        }
        peek.classList.add('on'); if (!raf) loop();
      });
      a.addEventListener('mouseleave', function () { peek.classList.remove('on'); if (pvid) pvid.pause(); });
    });
    window.addEventListener('mousemove', function (e) { x = e.clientX; y = e.clientY; }, { passive: true });
  }

  // Reveal on scroll
  var items = document.querySelectorAll('.reveal');
  if ('IntersectionObserver' in window) {
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (e) {
        if (e.isIntersecting) { e.target.classList.add('in'); io.unobserve(e.target); }
      });
    }, { threshold: 0.08, rootMargin: '0px 0px -40px 0px' });
    items.forEach(function (el, i) {
      el.style.transitionDelay = (i % 3) * 90 + 'ms';
      io.observe(el);
    });
  } else {
    items.forEach(function (el) { el.classList.add('in'); });
  }

  // Lightbox
  var shots = Array.prototype.slice.call(document.querySelectorAll('.shot'));
  if (!shots.length) return;

  var box = document.createElement('div');
  box.className = 'lightbox';
  box.setAttribute('role', 'dialog');
  box.setAttribute('aria-modal', 'true');
  box.setAttribute('aria-label', 'Photo viewer');
  box.innerHTML =
    '<button class="lb-btn lb-close" aria-label="Close">&#10005;</button>' +
    '<button class="lb-btn lb-prev" aria-label="Previous photo">&#8592;</button>' +
    '<img alt="">' +
    '<button class="lb-btn lb-next" aria-label="Next photo">&#8594;</button>' +
    '<div class="lb-count"></div>';
  document.body.appendChild(box);

  var img = box.querySelector('img');
  var count = box.querySelector('.lb-count');
  var current = 0;
  var lastFocus = null;

  function pad(n) { return (n < 10 ? '0' : '') + n; }

  function show(i) {
    current = (i + shots.length) % shots.length;
    var src = shots[current].querySelector('img');
    img.classList.add('swap');
    setTimeout(function () {
      img.src = src.currentSrc || src.src;
      img.alt = src.alt;
      img.classList.remove('swap');
    }, 120);
    count.textContent = pad(current + 1) + ' / ' + pad(shots.length);
  }
  function open(i) {
    lastFocus = document.activeElement;
    show(i);
    box.classList.add('open');
    document.body.classList.add('locked');
    box.querySelector('.lb-close').focus();
  }
  function close() {
    box.classList.remove('open');
    document.body.classList.remove('locked');
    if (lastFocus) lastFocus.focus();
  }

  shots.forEach(function (s, i) { s.addEventListener('click', function () { open(i); }); });
  box.querySelector('.lb-close').addEventListener('click', close);
  box.querySelector('.lb-prev').addEventListener('click', function () { show(current - 1); });
  box.querySelector('.lb-next').addEventListener('click', function () { show(current + 1); });
  box.addEventListener('click', function (e) { if (e.target === box) close(); });
  document.addEventListener('keydown', function (e) {
    if (!box.classList.contains('open')) return;
    if (e.key === 'Escape') close();
    if (e.key === 'ArrowLeft') show(current - 1);
    if (e.key === 'ArrowRight') show(current + 1);
  });

  // Swipe
  var startX = null;
  box.addEventListener('touchstart', function (e) { startX = e.touches[0].clientX; }, { passive: true });
  box.addEventListener('touchend', function (e) {
    if (startX === null) return;
    var dx = e.changedTouches[0].clientX - startX;
    if (Math.abs(dx) > 50) show(current + (dx < 0 ? 1 : -1));
    startX = null;
  });
})();

// Dark / light switch (dark by default, remembered per browser)
(function () {
  var root = document.documentElement;
  function label() {
    var dark = root.dataset.theme !== 'light';
    document.querySelectorAll('[data-theme-toggle]').forEach(function (b) {
      b.textContent = dark ? 'Light' : 'Dark';
      b.setAttribute('aria-label', dark ? 'Switch to light mode' : 'Switch to dark mode');
    });
  }
  document.addEventListener('click', function (e) {
    var b = e.target.closest && e.target.closest('[data-theme-toggle]');
    if (!b) return;
    root.dataset.theme = root.dataset.theme === 'light' ? 'dark' : 'light';
    try { localStorage.setItem('joe-theme', root.dataset.theme); } catch (err) {}
    label();
  });
  label();
})();
