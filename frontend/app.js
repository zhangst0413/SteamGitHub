(() => {
  'use strict';

  const statusEl = document.getElementById('status');
  const statusText = document.getElementById('status-text');
  const powerIcon = document.getElementById('power-icon');
  const toggle = document.getElementById('toggle');
  const toggleLabel = document.getElementById('toggle-label');
  const errorEl = document.getElementById('error');
  const hostsPathEl = document.getElementById('hosts-path');

  let status = { enabled: false, hostsPath: '' };
  let busy = false;
  let ready = false;

  function api() {
    const app = window.pywebview && window.pywebview.api;
    if (!app) {
      throw new Error('pywebview API 不可用');
    }
    return app;
  }

  function message(error) {
    return error instanceof Error ? error.message : String(error);
  }

  function normalize(value) {
    const data = value || {};
    return {
      enabled: Boolean(data.enabled),
      hostsPath: String(data.hosts_path || data.hostsPath || ''),
    };
  }

  function showError(error) {
    errorEl.textContent = message(error);
    errorEl.hidden = false;
  }

  function clearError() {
    errorEl.textContent = '';
    errorEl.hidden = true;
  }

  function render() {
    const enabled = ready && status.enabled;

    statusEl.classList.toggle('active', enabled);
    statusText.textContent = !ready
      ? '正在读取状态…'
      : status.enabled
        ? '加速已开启'
        : '加速已关闭';

    toggle.classList.toggle('active', enabled);
    toggle.disabled = busy || !ready;
    toggle.setAttribute('aria-pressed', String(enabled));
    toggle.setAttribute('aria-busy', String(busy));
    toggleLabel.textContent = !ready
      ? '正在读取…'
      : busy
        ? '处理中…'
        : status.enabled
          ? '关闭加速'
          : '开启加速';
    powerIcon.classList.toggle('busy', busy);

    hostsPathEl.textContent = status.hostsPath || '—';
    hostsPathEl.parentElement.title = status.hostsPath;
  }

  async function refresh() {
    status = normalize(await api().get_status());
    ready = true;
    clearError();
    render();
  }

  async function handleToggle() {
    if (busy || !ready) return;

    busy = true;
    clearError();
    render();

    try {
      status = normalize(await api().set_enabled(!status.enabled));
    } catch (error) {
      showError(error);
      try {
        status = normalize(await api().get_status());
      } catch (_) {
        // 状态读取失败时保留上次状态，错误信息已经显示给用户。
      }
    } finally {
      busy = false;
      render();
    }
  }

  function start() {
    const init = () => refresh().catch(showError);
    if (window.pywebview && window.pywebview.api) {
      init();
    } else {
      window.addEventListener('pywebviewready', init, { once: true });
    }
  }

  toggle.addEventListener('click', handleToggle);
  render();
  start();
})();
