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

  function toast(message) {
    var element = document.getElementById('toast');
    if (!element) return;
    element.textContent = message;
    element.classList.add('show', 'offline');
    window.setTimeout(() => {
      element.classList.remove('show', 'offline');
    }, 6000);
  }

  function setOnlineState(online) {
    document.documentElement.classList.toggle('is-offline', !online);
    var banner = document.getElementById('offline-banner');
    if (banner) banner.hidden = online;
  }

  function flushQueue() {
    var queue = readQueue();
    if (!queue.length) return;

    setOnlineState(true);
    var remaining = [];
    var sent = 0;

    var csrfMeta = document.querySelector('meta[name="csrf-token"]');
    var csrf = csrfMeta ? csrfMeta.getAttribute('content') : '';

    queue.forEach((item) => {
      var body = new URLSearchParams({ decision: item.decision, mode: 'queue', csrf: csrf });
      window
        .fetch('/triagem/' + item.id, {
          method: 'POST',
          body: body,
          credentials: 'same-origin',
          headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
        })
        .then((response) => {
          if (!response.ok) throw new Error('HTTP ' + response.status);
          sent += 1;
          var card = document.getElementById('card-' + item.id);
          if (card) card.remove();
        })
        .catch(() => {
          remaining.push(item);
        })
        .finally(() => {
          writeQueue(remaining);
          if (sent > 0) toast(sent + ' decisão(ões) enviada(s)');
        });
    });
  }

  function retryTriage(event) {
    var elt = event?.detail?.elt;
    if (!elt?.dataset) return;

    var decision = elt.dataset.decision;
    var id = elt.dataset.listingId;
    if (!decision || !id) return;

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
    if (event.target.closest('a, button, form.deck-actions')) return;
    var href = card.dataset.href;
    if (href.startsWith('/') && !href.startsWith('//')) window.location.assign(href);
  });

  // "Voltar" uses history when available (the href is a safe fallback for direct visits).
  document.addEventListener('click', (event) => {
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

  window.addEventListener('online', flushQueue);
  window.addEventListener('offline', () => {
    setOnlineState(false);
  });

  document.addEventListener('DOMContentLoaded', () => {
    setOnlineState(navigator.onLine !== false);
    flushQueue();
    if ('scrollRestoration' in window.history) {
      window.history.scrollRestoration = 'auto';
    }
  });
})();
