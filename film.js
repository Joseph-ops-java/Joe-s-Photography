(function () {
  var films = window.FILMS || [];
  if (!films.length) return;
  var $ = function (s) { return document.querySelector(s); };
  var stage = $('.stage'), frame = $('.frame'), poster = $('.poster'), pv = $('.pv');
  var prev = $('.peek.p-prev'), next = $('.peek.p-next');
  var player = $('.player'), box = $('.player-box');
  // Sound is on by default; a visitor can still mute with the Sound switch
  var i = 0, busy = false, sound = true;
  try { sound = localStorage.getItem('joe-sound-v2') !== 'off'; } catch (e) {}
  var soundBtn = $('[data-sound]');
  function pad(n) { return (n < 10 ? '0' : '') + n; }

  // start on the film named in the link (film.html#2)
  var h = parseInt(location.hash.slice(1), 10);
  if (h >= 1 && h <= films.length) i = h - 1;

  function peek(el, k) {
    if (k < 0 || k >= films.length) { el.hidden = true; return; }
    el.hidden = false;
    el.querySelector('.num').textContent = '( ' + (k + 1) + ' )';
    el.querySelector('img').src = films[k].poster; el.setAttribute('aria-label', (k < i ? 'Previous: ' : 'Next: ') + films[k].title);
  }

  function render() {
    var f = films[i];
    frame.style.setProperty('--ar', f.ar || 1.7778);
    poster.src = f.poster; poster.alt = f.title + ' — still';
    pv.classList.remove('on');
    if (f.preview && !matchMedia('(prefers-reduced-motion: reduce)').matches) {
      pv.src = f.preview; pv.muted = !sound; pv.load();
      var p = pv.play();
      if (p && p.then) p.then(function () { pv.classList.add('on'); }).catch(function () {
        // browser refused sound before any tap: fall back to silent
        pv.muted = true; pv.play().then(function () { pv.classList.add('on'); }).catch(function () {});
      });
    }
    $('.len').textContent = f.length || '';
    frame.setAttribute('aria-label', 'Play ' + f.title);
    $('.count').textContent = pad(i + 1) + '/' + pad(films.length);
    $('.tag').textContent = f.title;
    $('.year').textContent = f.year + (f.date ? ' · ' + f.date : '');
    $('.role').textContent = f.role;
    $('.note').textContent = f.note || '';
    peek(prev, i - 1); peek(next, i + 1);
  }

  function go(k) {
    if (busy || k < 0 || k >= films.length || k === i) return;
    busy = true; stage.classList.add('swapping');
    setTimeout(function () {
      i = k; render(); history.replaceState(null, '', '#' + (i + 1)); stage.classList.remove('swapping');
      setTimeout(function () { busy = false; }, 350);
    }, 280);
  }

  // input: wheel, keys, swipe, peeks
  var wheelLock = 0;
  window.addEventListener('wheel', function (e) {
    if (player.classList.contains('open')) return;
    var now = Date.now(); if (now - wheelLock < 700 || Math.abs(e.deltaY) < 12) return;
    wheelLock = now; go(i + (e.deltaY > 0 ? 1 : -1));
  }, { passive: true });
  document.addEventListener('keydown', function (e) {
    if (player.classList.contains('open')) { if (e.key === 'Escape') close(); return; }
    if (e.key === 'ArrowDown' || e.key === 'ArrowRight') go(i + 1);
    if (e.key === 'ArrowUp' || e.key === 'ArrowLeft') go(i - 1);
  });
  var y0 = null;
  stage.addEventListener('touchstart', function (e) { y0 = e.touches[0].clientY; }, { passive: true });
  stage.addEventListener('touchend', function (e) {
    if (y0 === null) return; var dy = y0 - e.changedTouches[0].clientY; y0 = null;
    if (Math.abs(dy) > 40) go(i + (dy > 0 ? 1 : -1));
  });
  prev.addEventListener('click', function () { go(i - 1); });
  next.addEventListener('click', function () { go(i + 1); });

  // Sound on / off for the preview loops (remembered)
  function paintSound() { if (soundBtn) { soundBtn.textContent = sound ? 'Sound on' : 'Sound off'; soundBtn.setAttribute('aria-pressed', sound); } }
  if (soundBtn) soundBtn.addEventListener('click', function () {
    sound = !sound; pv.muted = !sound; if (sound) pv.play().catch(function () {});
    try { localStorage.setItem('joe-sound-v2', sound ? 'on' : 'off'); } catch (e) {}
    paintSound();

  // Browsers only allow sound after the visitor's first tap, click or key press.
  // Until then the loop plays silently; the first interaction turns the sound on.
  function wake() {
    if (sound && pv.muted) { pv.muted = false; pv.play().catch(function () {}); }
    ['pointerdown', 'keydown', 'touchend'].forEach(function (t) { window.removeEventListener(t, wake, true); });
  }
  ['pointerdown', 'keydown', 'touchend'].forEach(function (t) { window.addEventListener(t, wake, true); });
  });
  paintSound();

  // Browsers only allow sound after the visitor's first tap, click or key press.
  // Until then the loop plays silently; the first interaction turns the sound on.
  function wake() {
    if (sound && pv.muted) { pv.muted = false; pv.play().catch(function () {}); }
    ['pointerdown', 'keydown', 'touchend'].forEach(function (t) { window.removeEventListener(t, wake, true); });
  }
  ['pointerdown', 'keydown', 'touchend'].forEach(function (t) { window.addEventListener(t, wake, true); });

  // follow links like film.html#3 while already on the page
  window.addEventListener('hashchange', function () {
    var n = parseInt(location.hash.slice(1), 10);
    if (n >= 1 && n <= films.length && n - 1 !== i) { busy = false; go(n - 1); }
  });

  // player: local .mp4 if given, otherwise the Instagram reel embed
  var lastFocus = null;
  function open() {
    var f = films[i]; lastFocus = document.activeElement;
    box.className = 'player-box' + (f.video ? ' wide' : '');
    pv.pause();
    box.innerHTML = f.video
      ? '<video src="' + f.video + '" controls autoplay playsinline poster="' + f.poster + '"></video>'
      : '<iframe src="https://www.instagram.com/reel/' + f.reel + '/embed" allowfullscreen loading="lazy" title="' + f.title + '"></iframe>';
    player.querySelector('.player-cap').textContent = f.title + ' · ' + f.role + ' · ' + (f.date ? f.date + ', ' : '') + f.year;
    player.classList.add('open'); document.body.classList.add('locked'); player.querySelector('.lb-close').focus();
  }
  function close() {
    player.classList.remove('open'); document.body.classList.remove('locked'); box.innerHTML = ''; pv.play().catch(function () {});
    if (lastFocus) lastFocus.focus();
  }
  frame.addEventListener('click', open);
  player.querySelector('.lb-close').addEventListener('click', close);
  player.addEventListener('click', function (e) { if (e.target === player) close(); });

  render();
})();
