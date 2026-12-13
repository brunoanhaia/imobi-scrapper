/*
 * Small resilience layer for an unstable connection.
 *
 * - tells the user when the browser is offline;
 * - a triage POST that fails is retried once and then stored in localStorage;
 *   the queue is flushed when the connection comes back;
 * - keeps the scroll position when going back from a listing to the list.
 */
(() => {
  'use strict';

  var QUEUE_KEY = 'imovel.triage.queue';

  function readQueue() {
    try {
      var raw = window.localStorage.getItem(QUEUE_KEY);
      var parsed = raw ? JSON.parse(raw) : [];
      return Array.isArray(parsed) ? parsed : [];
    } catch {
      // Corrupted or disabled localStorage: behave like an empty queue.
      return [];
    }
  }

  function writeQueue(items) {
    try {  // NOPMD - pmd/pmd#4054 false positive on try/catch
      window.localStorage.setItem(QUEUE_KEY, JSON.stringify(items));
    } catch (error) {
      // Storage full or disabled: the decision stays in memory for this page only.
      return;
    }
  }

  function enqueue(item) {
    var queue = readQueue();
    queue.push(item);
    writeQueue(queue);
  }

  var flushing = false;
  var toastTimer = null;

  function ignoreError() {
    // A failed queue flush is retried on the next online/DOMContentLoaded event.
  }

  function toast(message) {
    var element = document.getElementById('toast');
    if (!element) return;
    if (toastTimer !== null) window.clearTimeout(toastTimer);
    element.classList.remove('show', 'offline');
    element.textContent = message;
    element.classList.add('show', 'offline');
    toastTimer = window.setTimeout(() => {
      element.classList.remove('show', 'offline');
      toastTimer = null;
    }, 6000);
  }

  function setOnlineState(online) {
    document.documentElement.classList.toggle('is-offline', !online);
    var banner = document.getElementById('offline-banner');
    // The deck submits a plain form, so the queue promise does not apply there.
    if (banner) banner.hidden = online || document.getElementById('deck') !== null;
  }

  /* eslint-disable complexity */
  async function flushQueue() {
    if (flushing) return;
    var queue = readQueue();
    if (!queue.length) return;

    flushing = true;
    setOnlineState(true);
    var sent = 0;
    var rejected = 0;
    var authLost = false;

    var csrfMeta = document.querySelector('meta[name="csrf-token"]');
    var csrf = csrfMeta ? csrfMeta.getAttribute('content') : '';

    while (queue.length) {
      var item = queue[0];
      var body = new URLSearchParams({ decision: item.decision, mode: 'queue', csrf: csrf });
      try {
        var response = await window.fetch('/triagem/' + item.id, {
          method: 'POST',
          body: body,
          credentials: 'same-origin',
          redirect: 'manual',
          headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
        });
        if (response.type === 'opaqueredirect' || response.status === 401 || response.status === 403) {
          authLost = true;
          break;
        }
        if (response.ok) {
          sent += 1;
          queue.shift();
          writeQueue(queue);
          var card = document.getElementById('card-' + item.id);
          if (card) card.remove();
          continue;
        }
        if (response.status >= 400 && response.status < 500) {
          // A stale CSRF token or an invalid decision will never succeed on retry.
          rejected += 1;
          queue.shift();
          writeQueue(queue);
          continue;
        }
        break; // 5xx/network: keep this and the following decisions for the next flush
      } catch {
        break;
      }
    }

    flushing = false;
    if (authLost) {
      window.location.assign('/login');
      return;
    }
    var parts = [];
    if (sent > 0) parts.push(sent + ' decisão(ões) enviada(s)');
    if (rejected > 0) parts.push(rejected + ' decisão(ões) não puderam ser salvas');
    if (parts.length) toast(parts.join(' · '));
  }
  /* eslint-enable complexity */

  function retryTriage(event) {
    var elt = event?.detail?.elt;
    if (!elt?.dataset) return;

    var decision = elt.dataset.decision;
    var id = elt.dataset.listingId;
    if (!decision || !id) return;

    // 4xx is permanent (expired CSRF, invalid id): do not retry it on every reload.
    if (event.type === 'htmx:responseError') {
      var status = event.detail?.xhr?.status || 0;
      if (status >= 400 && status < 500) return;
    }

    enqueue({ id: id, decision: decision, at: Date.now() });
    toast('Sem conexão — decisão guardada, envio quando voltar');
  }

  document.addEventListener('htmx:sendError', retryTriage);
  document.addEventListener('htmx:responseError', retryTriage);
  document.addEventListener('htmx:afterRequest', (event) => {
    if (event.detail.elt?.dataset?.decision) {
      event.detail.elt.classList.add('is-sent');
    }
  });

  // Tapping the card (not a button or link) opens the listing page.
  document.addEventListener('click', (event) => {
    var card = event.target.closest('[data-href]');
    if (!card) return;
    // The deck owns its own tap/swipe handling in deck-enhance.js.
    if (card.closest('#deck')) return;
    if (event.target.closest('a, button, .deck-actions')) return;
    var href = card.dataset.href;
    if (href.startsWith('/') && !href.startsWith('//')) window.location.assign(href);
  });

  // "Voltar" uses history when available (the href is a safe fallback for direct visits).
  document.addEventListener('click', (event) => {
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    var back = event.target.closest('[data-back-link]');
    if (!back) return;
    if (window.history.length <= 1) return;
    event.preventDefault();
    window.history.back();
  });

  // The browser can restore a list from bfcache after a triage; reload so the card is gone.
  window.addEventListener('pageshow', (event) => {
    if (event.persisted) window.location.reload();
  });

  window.addEventListener('online', () => flushQueue().catch(ignoreError));
  window.addEventListener('offline', () => {
    setOnlineState(false);
  });

  document.addEventListener('DOMContentLoaded', () => {
    setOnlineState(navigator.onLine !== false);
    flushQueue().catch(ignoreError);
    if ('scrollRestoration' in window.history) {
      window.history.scrollRestoration = 'auto';
    }
  });
})();
