/* Трекер привычек — клиентское поведение (темы, навигация, меню, тосты, графики) */
(function () {
  'use strict';

  var root = document.documentElement;
  var store = {
    get: function (key, fallback) {
      try {
        var value = window.localStorage.getItem(key);
        return value === null ? fallback : value;
      } catch (e) {
        return fallback;
      }
    },
    set: function (key, value) {
      try { window.localStorage.setItem(key, value); } catch (e) { /* ignore */ }
    }
  };

  /* ------------------------------- Тема ------------------------------- */

  function currentTheme() {
    return root.dataset.theme === 'dark' ? 'dark' : 'light';
  }

  function applyTheme(theme, persist) {
    root.dataset.theme = theme === 'dark' ? 'dark' : 'light';
    if (persist) store.set('tracker-theme', root.dataset.theme);
    var meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute('content', root.dataset.theme === 'dark' ? '#0B1020' : '#4F46E5');
    document.querySelectorAll('[data-theme-toggle]').forEach(function (btn) {
      btn.setAttribute('aria-pressed', root.dataset.theme === 'dark' ? 'true' : 'false');
    });
    applyChartTheme();
    document.dispatchEvent(new CustomEvent('themechange', { detail: { theme: root.dataset.theme } }));
  }

  function toggleTheme() {
    applyTheme(currentTheme() === 'dark' ? 'light' : 'dark', true);
  }

  /* --------------------------- Навигация / дровер --------------------------- */

  function setNavVariant(variant, persist) {
    var value = variant === 'menu' ? 'menu' : 'pwa';
    root.dataset.nav = value;
    if (persist) store.set('tracker-nav', value);
    document.querySelectorAll('[data-nav-set]').forEach(function (btn) {
      var active = btn.dataset.navSet === value;
      btn.classList.toggle('is-active', active);
      btn.setAttribute('aria-pressed', active ? 'true' : 'false');
    });
    if (value === 'pwa') closeDrawer();
  }

  function openDrawer() {
    root.classList.add('drawer-open');
    var backdrop = document.querySelector('.sidebar-backdrop');
    if (backdrop) backdrop.hidden = false;
    document.querySelectorAll('[data-drawer-open]').forEach(function (btn) {
      btn.setAttribute('aria-expanded', 'true');
    });
    var first = document.querySelector('.sidebar .nav-link');
    if (first) first.focus({ preventScroll: true });
  }

  function closeDrawer() {
    root.classList.remove('drawer-open');
    var backdrop = document.querySelector('.sidebar-backdrop');
    if (backdrop) backdrop.hidden = true;
    document.querySelectorAll('[data-drawer-open]').forEach(function (btn) {
      btn.setAttribute('aria-expanded', 'false');
    });
  }

  function isDesktop() {
    return window.matchMedia('(min-width: 1024px)').matches;
  }

  /* ------------------------------- Меню «…» ------------------------------- */

  function closeMenus(except) {
    document.querySelectorAll('.menu.is-open').forEach(function (menu) {
      if (menu !== except) menu.classList.remove('is-open');
    });
  }

  /* ------------------------------- Модалки ------------------------------- */

  function openModal(id) {
    var modal = document.querySelector(id);
    if (!modal) return;
    modal.classList.add('is-open');
    modal.setAttribute('aria-hidden', 'false');
    document.body.style.overflow = 'hidden';
    var focusable = modal.querySelector('input, button, select, textarea, [href]');
    if (focusable) focusable.focus({ preventScroll: true });
  }

  function closeModal(modal) {
    if (!modal) return;
    modal.classList.remove('is-open');
    modal.setAttribute('aria-hidden', 'true');
    if (!document.querySelector('.modal.is-open')) document.body.style.overflow = '';
  }

  /* ------------------------------- Тосты ------------------------------- */

  function showToast(message, kind) {
    var host = document.getElementById('toasts');
    if (!host || !message) return;
    var toast = document.createElement('div');
    toast.className = 'toast toast--' + (kind || 'success');
    toast.setAttribute('data-autohide', '');
    var text = document.createElement('span');
    text.className = 'toast__text';
    text.textContent = message;
    var close = document.createElement('button');
    close.type = 'button';
    close.className = 'toast__close';
    close.setAttribute('aria-label', 'Закрыть');
    close.textContent = '×';
    toast.appendChild(text);
    toast.appendChild(close);
    host.appendChild(toast);
    window.setTimeout(function () { removeToast(toast); }, 4500);
  }

  function removeToast(toast) {
    if (!toast || !toast.parentNode) return;
    toast.style.opacity = '0';
    window.setTimeout(function () {
      if (toast.parentNode) toast.parentNode.removeChild(toast);
    }, 160);
  }

  /* ------------------------------- Графики ------------------------------- */

  function cssVar(name) {
    return getComputedStyle(root).getPropertyValue(name).trim();
  }

  function chartTheme() {
    return {
      text: cssVar('--text') || '#111827',
      muted: cssVar('--muted') || '#6B7280',
      border: cssVar('--border') || '#E5E7EB',
      surface: cssVar('--surface') || '#FFFFFF',
      primary: cssVar('--primary') || '#4F46E5',
      success: cssVar('--success') || '#16A34A',
      warning: cssVar('--warning') || '#F59E0B',
      danger: cssVar('--danger') || '#DC2626',
      fire: cssVar('--fire') || '#F97316'
    };
  }

  function applyChartTheme() {
    if (!window.Chart) return;
    var theme = chartTheme();
    window.Chart.defaults.color = theme.muted;
    window.Chart.defaults.borderColor = theme.border;
    window.Chart.defaults.font.family = cssVar('--font') || 'Inter, system-ui, sans-serif';
    window.Chart.defaults.font.size = 12;
  }

  /* ------------------------------- numeric stepper ------------------------------- */

  function adjustStepper(button) {
    var wrap = button.closest('[data-stepper]');
    if (!wrap) return;
    var input = wrap.querySelector('input');
    if (!input) return;
    var step = parseFloat(input.getAttribute('step') || wrap.dataset.step || '1');
    var min = input.min !== '' ? parseFloat(input.min) : -Infinity;
    var max = input.max !== '' ? parseFloat(input.max) : Infinity;
    var dir = button.dataset.stepDir === 'down' ? -1 : 1;
    var value = parseFloat(input.value || '0') + dir * step;
    value = Math.max(min, Math.min(max, Math.round(value * 100) / 100));
    input.value = String(value);
    input.dispatchEvent(new Event('input', { bubbles: true }));
    input.dispatchEvent(new Event('change', { bubbles: true }));
    if (window.htmx) window.htmx.trigger(input, 'change');
  }

  /* ------------------------------- Разное ------------------------------- */

  function confirmAction(element, event) {
    var message = element.getAttribute('data-confirm');
    if (message && !window.confirm(message)) {
      event.preventDefault();
      event.stopImmediatePropagation();
      return false;
    }
    return true;
  }

  document.addEventListener('click', function (event) {
    var target = event.target;

    var themeBtn = target.closest('[data-theme-toggle]');
    if (themeBtn) { event.preventDefault(); toggleTheme(); return; }

    var navBtn = target.closest('[data-nav-set]');
    if (navBtn) { event.preventDefault(); setNavVariant(navBtn.dataset.navSet, true); return; }

    if (target.closest('[data-drawer-open]')) { event.preventDefault(); openDrawer(); return; }
    if (target.closest('[data-drawer-close]')) { closeDrawer(); return; }

    var menuToggle = target.closest('[data-menu-toggle]');
    if (menuToggle) {
      event.preventDefault();
      var menu = menuToggle.closest('.menu');
      if (menu) {
        var willOpen = !menu.classList.contains('is-open');
        closeMenus(menu);
        menu.classList.toggle('is-open', willOpen);
        menuToggle.setAttribute('aria-expanded', willOpen ? 'true' : 'false');
      }
      return;
    }
    if (!target.closest('.menu')) closeMenus();

    var modalOpen = target.closest('[data-modal-open]');
    if (modalOpen) { event.preventDefault(); openModal(modalOpen.dataset.modalOpen); return; }
    var modalClose = target.closest('[data-modal-close]');
    if (modalClose) {
      event.preventDefault();
      closeModal(modalClose.closest('.modal'));
      return;
    }

    var toastClose = target.closest('[data-toast-close]');
    if (toastClose) { removeToast(toastClose.closest('.toast')); return; }

    var stepBtn = target.closest('[data-step-dir]');
    if (stepBtn) { event.preventDefault(); adjustStepper(stepBtn); return; }

    var confirmEl = target.closest('[data-confirm]');
    if (confirmEl) { confirmAction(confirmEl, event); }
  }, false);

  document.addEventListener('submit', function (event) {
    var form = event.target;
    if (form.hasAttribute('data-confirm') && !confirmAction(form, event)) return;
    form.removeAttribute('data-dirty');
  }, false);

  document.addEventListener('keydown', function (event) {
    if (event.key !== 'Escape') return;
    var modal = document.querySelector('.modal.is-open');
    if (modal) { closeModal(modal); return; }
    closeMenus();
    if (root.classList.contains('drawer-open')) closeDrawer();
  });

  window.addEventListener('resize', function () {
    if (isDesktop() && root.classList.contains('drawer-open')) closeDrawer();
  });

  /* грязная форма */
  document.addEventListener('input', function (event) {
    var form = event.target.closest('form[data-dirty-guard]');
    if (form) form.setAttribute('data-dirty', 'true');
  }, true);

  document.addEventListener('click', function (event) {
    var link = event.target.closest('a[href]');
    if (!link || link.target === '_blank' || event.metaKey || event.ctrlKey) return;
    var form = document.querySelector('form[data-dirty-guard][data-dirty="true"]');
    if (form && !window.confirm('Изменения не сохранены. Уйти со страницы?')) {
      event.preventDefault();
      event.stopImmediatePropagation();
    }
  }, true);

  window.addEventListener('beforeunload', function (event) {
    if (document.querySelector('form[data-dirty-guard][data-dirty="true"]')) {
      event.preventDefault();
      event.returnValue = '';
    }
  });

  /* HTMX */
  document.addEventListener('htmx:afterSwap', function () {
    document.querySelectorAll('.toast[data-autohide]').forEach(function (toast) {
      if (toast.dataset.bound) return;
      toast.dataset.bound = '1';
      window.setTimeout(function () { removeToast(toast); }, 4500);
    });
    document.dispatchEvent(new CustomEvent('htmx:contentUpdated'));
  });
  document.addEventListener('htmx:responseError', function (event) {
    var status = event.detail && event.detail.xhr ? event.detail.xhr.status : 0;
    if (status === 422) showToast('Проверьте введённые данные', 'error');
    else showToast('Что-то пошло не так. Попробуйте ещё раз', 'error');
  });

  /* Service worker */
  if ('serviceWorker' in navigator && window.isSecureContext) {
    window.addEventListener('load', function () {
      navigator.serviceWorker.register('/sw.js').catch(function () { /* демо */ });
    });
  }

  function init() {
    setNavVariant(root.dataset.nav || 'pwa', false);
    applyTheme(root.dataset.theme || 'light', false);
    document.querySelectorAll('.toast[data-autohide]').forEach(function (toast) {
      window.setTimeout(function () { removeToast(toast); }, 5000);
    });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }

  window.App = {
    store: store,
    showToast: showToast,
    toggleTheme: toggleTheme,
    setNavVariant: setNavVariant,
    openModal: openModal,
    closeModal: function (id) { closeModal(typeof id === 'string' ? document.querySelector(id) : id); },
    chartTheme: chartTheme,
    cssVar: cssVar
  };
})();
