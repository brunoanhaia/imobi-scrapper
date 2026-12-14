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

  function isAuthLoss(response) {
    return response.type === 'opaqueredirect' || response.status === 401 || response.status === 403;
  }

  async function sendQueued(item, csrf) {
    var body = new URLSearchParams({ decision: item.decision, mode: 'queue', csrf: csrf });
    var response;
    try {
      response = await window.fetch('/triagem/' + item.id, {
        method: 'POST',
        body: body,
        credentials: 'same-origin',
        redirect: 'manual',
        headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
      });
    } catch {
      return 'retry';
    }
    if (isAuthLoss(response)) return 'auth';
    if (response.ok) return 'sent';
    if (response.status >= 400 && response.status < 500) return 'rejected';
    return 'retry'; // 5xx: keep this and the following decisions for the next flush
  }

  function removeQueuedCard(item) {
    var card = document.getElementById('card-' + item.id);
    if (card) card.remove();
  }

  function applyQueuedResult(result, queue, stats) {
    if (result === 'sent') {
      stats.sent += 1;
      removeQueuedCard(queue[0]);
    } else {
      stats.rejected += 1;
    }
    queue.shift();
    writeQueue(queue);
  }

  async function drainQueue(queue, csrf) {
    var stats = { sent: 0, rejected: 0, auth: false };
    while (queue.length) {
      var result = await sendQueued(queue[0], csrf);
      if (result === 'auth' || result === 'retry') {
        stats.auth = result === 'auth';
        break;
      }
      applyQueuedResult(result, queue, stats);
    }
    return stats;
  }

  function showFlushResult(stats) {
    var parts = [];
    if (stats.sent > 0) parts.push(stats.sent + ' decisão(ões) enviada(s)');
    if (stats.rejected > 0) parts.push(stats.rejected + ' decisão(ões) não puderam ser salvas');
    if (parts.length) toast(parts.join(' · '));
  }

  async function flushQueue() {
    if (flushing || ['/login', '/setup'].includes(window.location.pathname)) return;
    var queue = readQueue();
    if (!queue.length) return;

    flushing = true;
    setOnlineState(true);
    var csrfMeta = document.querySelector('meta[name="csrf-token"]');
    var csrf = csrfMeta ? csrfMeta.getAttribute('content') : '';
    var stats = await drainQueue(queue, csrf);
    flushing = false;
    if (stats.auth) {
      window.location.assign('/login');
      return;
    }
    if (stats.sent > 0 && document.getElementById('listing-count')) {
      window.location.reload();
      return;
    }
    showFlushResult(stats);
  }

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
  function leavesCurrentList(decision) {
    var current = {
      '/interessados': 'yes',
      '/talvez': 'maybe',
      '/descartados': 'no',
    }[window.location.pathname];
    return !current || decision !== current;
  }

  document.addEventListener('htmx:afterRequest', (event) => {
    if (!event.detail.successful) return;
    var elt = event.detail.requestConfig?.elt;
    if (elt?.dataset?.decision) {
      elt.classList.add('is-sent');
      if (leavesCurrentList(elt.dataset.decision)) adjustListingCount(-1);
    } else if (elt?.dataset?.undo && event.detail.xhr.responseText.includes('afterbegin:#cards')) {
      adjustListingCount(1);
    }
  });

  function adjustListingCount(delta) {
    var count = document.getElementById('listing-count');
    if (!count) return;
    var current = Number.parseInt(count.textContent || '0', 10);
    count.textContent = String(Math.max(0, current + delta));
  }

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
