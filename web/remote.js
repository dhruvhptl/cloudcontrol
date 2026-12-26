const pairing = document.getElementById('pairing');
const controls = document.getElementById('controls');
const disconnect = document.getElementById('disconnect');
const settings = document.getElementById('settings');
const settingsOpen = document.getElementById('settings-open');
const status = document.getElementById('status');
const query = document.getElementById('query');
const voiceInput = document.getElementById('voice-input');
const voiceFeedback = document.getElementById('voice-feedback');
const microphone = document.getElementById('microphone');
const agentProgress = document.getElementById('agent-progress');
const displaySelect = document.getElementById('display');
const inputFeedback = document.getElementById('input-feedback');
const keyboardText = document.getElementById('keyboard-text');
const keyboardSend = document.getElementById('keyboard-send');
let browserField = null;
let agentPoll;
const preview = location.hash === '#preview';
const launchParams = new URLSearchParams(location.hash.slice(1));
const pairingCode = launchParams.get('pair');
let openSettingsOnPair = launchParams.get('settings') === '1';
const previewDisplay = { id: 'preview', label: 'TV', primary: false };
function pairingStorage(value) {
  try {
    if (value === undefined) return sessionStorage.getItem('cloudcontrol-code') || '';
    if (value) sessionStorage.setItem('cloudcontrol-code', value);
    else sessionStorage.removeItem('cloudcontrol-code');
  } catch {
    // Some camera previews and private browsers disable session storage.
  }
  return '';
}
let code = preview ? 'preview' : pairingCode || pairingStorage();
let queue = Promise.resolve();

function message(text, error = false) {
  status.textContent = text;
  status.classList.toggle('error', error);
}

function voiceMessage(text, error = false) {
  voiceFeedback.textContent = text;
  voiceFeedback.classList.toggle('error', error);
}

function updateDevice(data) {
  document.getElementById('active-window').textContent = data.browser_title || data.window || 'Waiting for browser';
  document.getElementById('target-label').textContent = preview ? 'Preview · TV' : data.display?.label || 'Connected';
  document.getElementById('model-setup').hidden = !data.local;
  if (data.displays && JSON.stringify(data.displays) !== displaySelect.dataset.displays) {
    const automatic = new Option('Automatic', 'auto');
    displaySelect.replaceChildren(automatic, ...data.displays.map(display => {
      const option = document.createElement('option');
      option.value = display.id;
      option.textContent = display.label + (display.primary ? ' · primary' : '');
      return option;
    }));
    displaySelect.dataset.displays = JSON.stringify(data.displays);
  }
  if (data.display && document.activeElement !== displaySelect) displaySelect.value = data.display_mode === 'auto' ? 'auto' : data.display.id;
}

function showPaired(paired) {
  pairing.hidden = paired;
  controls.hidden = !paired;
  settingsOpen.hidden = !paired;
}

async function api(path, body) {
  if (preview) {
    if (path === '/api/status') return { display: previewDisplay, displays: [previewDisplay], browser_title: 'YouTube', display_mode: 'auto' };
    return { ok: true, message: body?.action === 'trackpad' ? '' : 'Preview mode' };
  }
  const options = { headers: { Authorization: `Bearer ${code}` } };
  if (body) {
    options.method = 'POST';
    options.headers['Content-Type'] = 'application/json';
    options.body = JSON.stringify(body);
  }
  let response;
  try {
    response = await fetch(path, options);
  } catch {
    throw new Error('Cannot reach CloudControl. Check that both devices are on the same Wi-Fi and scan the current QR again.');
  }
  const data = await response.json();
  if (response.status === 401) {
    pairingStorage('');
    showPaired(false);
  }
  if (!response.ok) throw new Error(data.error);
  return data;
}

async function connect() {
  try {
    const data = await api('/api/status');
    if (!preview) pairingStorage(code);
    if (pairingCode) {
      try { history.replaceState(null, '', location.pathname + location.search); } catch { /* Embedded browser. */ }
    }
    showPaired(true);
    updateDevice(data);
    if (openSettingsOnPair && data.local) {
      settings.showModal();
      openSettingsOnPair = false;
    }
    message('');
  } catch (error) {
    message(error.message, true);
  }
}

function command(action, extra = {}) {
  const pairedCode = code;
  const input = action === 'trackpad' || action.startsWith('keyboard_');
  return queue = queue.then(async () => {
    if (controls.hidden || code !== pairedCode) return false;
    try {
      const data = await api('/api/command', { action, ...extra });
      if (input) {
        inputFeedback.textContent = data.message || '';
        inputFeedback.classList.remove('error');
      } else {
        message(data.message || 'Command sent');
      }
      if (action === 'trackpad' && extra.click === 'left' && 'field' in data) {
        resetTyping();
        setBrowserField(data.field);
        if (browserField && !document.getElementById('mouse-view').hidden) {
          selectView('keyboard-view');
          keyboardText.focus({ preventScroll: true });
        }
      }
      if (['open_url', 'youtube', 'search', 'play_video', 'back', 'select_display'].includes(action)
          || action === 'keyboard_key' || action === 'keyboard_submit') {
        resetTyping();
        setBrowserField(null);
      }
      if (action === 'voice') {
        voiceMessage(data.message || 'AI task started.');
        if (data.task) watchAgent(data.task);
      }
      return data;
    } catch (error) {
      if (input) {
        inputFeedback.textContent = error.message;
        inputFeedback.classList.add('error');
      } else {
        message(error.message, true);
      }
      if (action === 'voice') voiceMessage(error.message, true);
      return false;
    }
  });
}

const trackpad = document.getElementById('trackpad');
const fingers = new Map();
let gesture;
let multiFrame;
let pendingX = 0;
let pendingY = 0;
let pendingWheel = 0;
let pendingZoom = 0;
let pointerRequests = 0;
let pointerTimer;

function schedulePointer() {
  if (pointerRequests || pointerTimer || controls.hidden || (!pendingX && !pendingY && !pendingWheel && !pendingZoom)) return;
  pointerTimer = setTimeout(() => {
    pointerTimer = undefined;
    flushPointer();
  }, 24);
}

function flushPointer(extra = {}) {
  clearTimeout(pointerTimer);
  pointerTimer = undefined;
  const dx = Math.max(-1000, Math.min(1000, Math.round(pendingX)));
  const dy = Math.max(-1000, Math.min(1000, Math.round(pendingY)));
  pendingX = pendingY = 0;
  const zoom = extra.click ? 0 : Math.sign(pendingZoom);
  const wheel = extra.click || zoom ? 0 : Math.sign(pendingWheel);
  pendingZoom -= zoom;
  pendingWheel -= wheel;
  if (controls.hidden || !(dx || dy || extra.click || wheel || zoom)) return;
  pointerRequests += 1;
  command('trackpad', { dx, dy, ...extra, ...(wheel ? { wheel } : {}), ...(zoom ? { zoom } : {}) }).finally(() => {
    pointerRequests -= 1;
    schedulePointer();
  });
}

function twoFingerPosition() {
  const [first, second] = fingers.values();
  return { y: (first.y + second.y) / 2, span: Math.hypot(first.x - second.x, first.y - second.y) };
}

function updateTwoFingerGesture() {
  multiFrame = undefined;
  if (!gesture?.multi || fingers.size !== 2) return;
  const position = twoFingerPosition();
  const distance = position.span - gesture.span;
  const travel = position.y - gesture.y;
  if (!gesture.mode && Math.max(Math.abs(distance), Math.abs(travel)) >= 14) {
    gesture.mode = Math.abs(distance) > Math.abs(travel) * 1.2 ? 'zoom' : 'scroll';
  }
  if (gesture.mode === 'zoom') {
    const steps = Math.trunc(distance / 24);
    gesture.span += steps * 24;
    pendingZoom = Math.max(-4, Math.min(4, pendingZoom + steps));
  } else if (gesture.mode === 'scroll') {
    const steps = Math.trunc(travel / 18);
    gesture.y += steps * 18;
    pendingWheel = Math.max(-4, Math.min(4, pendingWheel + steps));
  }
  schedulePointer();
}

trackpad.addEventListener('pointerdown', event => {
  if (fingers.size >= 2 || (event.pointerType === 'mouse' && event.button !== 0)) return;
  event.preventDefault();
  try { trackpad.setPointerCapture(event.pointerId); } catch { /* The pointer may already be released. */ }
  fingers.set(event.pointerId, { x: event.clientX, y: event.clientY });
  if (fingers.size === 1) gesture = { moved: false, multi: false };
  else gesture = { ...twoFingerPosition(), multi: true, mode: null };
});

trackpad.addEventListener('pointermove', event => {
  const previous = fingers.get(event.pointerId);
  if (!previous || !gesture) return;
  const point = { x: event.clientX, y: event.clientY };
  if (gesture.multi) {
    fingers.set(event.pointerId, point);
    if (fingers.size === 2 && multiFrame === undefined) multiFrame = requestAnimationFrame(updateTwoFingerGesture);
    return;
  }
  const dx = point.x - previous.x;
  const dy = point.y - previous.y;
  if (!gesture.moved && Math.hypot(dx, dy) < 5) return;
  fingers.set(event.pointerId, point);
  gesture.moved = true;
  pendingX += dx * 2;
  pendingY += dy * 2;
  schedulePointer();
});

for (const eventName of ['pointerup', 'pointercancel', 'lostpointercapture']) {
  trackpad.addEventListener(eventName, event => {
    if (fingers.has(event.pointerId) && multiFrame !== undefined) {
      cancelAnimationFrame(multiFrame);
      if (eventName === 'pointerup') updateTwoFingerGesture();
      multiFrame = undefined;
    }
    if (!fingers.delete(event.pointerId) || fingers.size) return;
    if (eventName === 'pointerup' && !gesture?.multi && !gesture?.moved) flushPointer({ click: 'left' });
    else schedulePointer();
    gesture = undefined;
  });
}

trackpad.addEventListener('contextmenu', event => event.preventDefault());
trackpad.addEventListener('keydown', event => {
  const steps = { ArrowUp: [0, -20], ArrowDown: [0, 20], ArrowLeft: [-20, 0], ArrowRight: [20, 0] };
  if (event.key === 'Enter' || event.key === ' ') {
    event.preventDefault();
    flushPointer({ click: 'left' });
  } else if (steps[event.key]) {
    event.preventDefault();
    pendingX += steps[event.key][0];
    pendingY += steps[event.key][1];
    schedulePointer();
  }
});

for (const button of document.querySelectorAll('[data-click]')) {
  button.addEventListener('click', () => flushPointer({ click: button.dataset.click }));
}

let syncedText = '';
let typingTarget;
let typingJob;
let typingTimer;
let typingRevision = 0;
let typingFailed = false;
let composing = false;
const segmenter = typeof Intl.Segmenter === 'function' ? new Intl.Segmenter(undefined, { granularity: 'grapheme' }) : null;
const characters = text => segmenter ? Array.from(segmenter.segment(text), item => item.segment) : Array.from(text);

function resetTyping() {
  clearTimeout(typingTimer);
  typingRevision += 1;
  typingFailed = false;
  composing = false;
  syncedText = keyboardText.value = '';
  typingTarget = undefined;
}

function scheduleTyping() {
  clearTimeout(typingTimer);
  if (!typingJob && !typingFailed && !composing && keyboardText.value !== syncedText) {
    typingTimer = setTimeout(syncTyping, 45);
  }
}

function syncTyping() {
  if (typingJob) return typingJob;
  const revision = typingRevision;
  typingJob = (async () => {
    while (typingRevision === revision && !typingFailed && !composing && keyboardText.value !== syncedText) {
      const value = keyboardText.value;
      const before = characters(syncedText);
      const after = characters(value);
      let shared = 0;
      while (shared < before.length && shared < after.length && before[shared] === after[shared]) shared++;
      const result = await command('keyboard_edit', {
        erase: before.length - shared, text: after.slice(shared).join(''),
        target: typingTarget, field: browserField,
      });
      if (typingRevision !== revision) return false;
      if (!result) {
        typingFailed = true;
        return false;
      }
      syncedText = value;
      typingTarget = result.target;
    }
    return !typingFailed && !composing;
  })().finally(() => {
    typingJob = undefined;
    scheduleTyping();
  });
  return typingJob;
}

keyboardText.addEventListener('input', event => { if (!event.isComposing) scheduleTyping(); });
keyboardText.addEventListener('compositionstart', () => { composing = true; });
keyboardText.addEventListener('compositionend', () => { composing = false; scheduleTyping(); });

for (const button of document.querySelectorAll('[data-key]')) {
  button.addEventListener('click', async () => {
    if (button.dataset.key === 'backspace' && keyboardText.value) {
      keyboardText.value = characters(keyboardText.value).slice(0, -1).join('');
      scheduleTyping();
      return;
    }
    if (await syncTyping()) command('keyboard_key', { key: button.dataset.key });
  });
}

document.getElementById('keyboard-form').addEventListener('submit', async event => {
  event.preventDefault();
  if (keyboardSend.disabled) return;
  keyboardSend.disabled = true;
  if (await syncTyping() && await command('keyboard_submit', { field: browserField, target: typingTarget })) keyboardText.blur();
  keyboardSend.disabled = false;
});

function setBrowserField(field) {
  browserField = field === 'search' || field === 'text' ? field : null;
  const target = document.getElementById('keyboard-target');
  target.hidden = !browserField;
  target.textContent = browserField === 'search' ? 'Browser search selected' : 'Browser text field selected';
  keyboardText.enterKeyHint = browserField === 'search' ? 'search' : 'enter';
  keyboardSend.textContent = browserField === 'search' ? 'Search' : 'Enter';
}

function watchAgent(task) {
  clearTimeout(agentPoll);
  const labels = { starting: 'Starting AI…', running: 'AI is working…', awaiting_feedback: 'NOCA needs approval or input on the laptop.', completed: 'AI task completed.', failed: 'AI task failed.', stopped: 'AI task stopped.', paused: 'AI task paused.', interrupted: 'AI task interrupted.' };
  const active = !['completed', 'failed', 'stopped', 'idle'].includes(task.state);
  agentProgress.hidden = !active;
  document.getElementById('agent-status').textContent = task.message || labels[task.state] || task.state;
  voiceMessage(task.message || labels[task.state] || task.state, task.state === 'failed');
  if (active && !controls.hidden) {
    agentPoll = setTimeout(async () => {
      try {
        const data = await api('/api/command', { action: 'agent_status' });
        watchAgent(data.task);
      } catch (error) {
        voiceMessage(error.message, true);
      }
    }, 1300);
  }
}

document.getElementById('voice-form').addEventListener('submit', event => {
  event.preventDefault();
  const text = voiceInput.value.trim();
  if (!text) return;
  voiceInput.blur();
  voiceMessage('Sending command…');
  command('voice', { text });
});

function dictate(button, field, feedback, onward) {
  const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  const useKeyboard = () => {
    field.focus({ preventScroll: true });
    feedback(onward ? `Use the microphone on your phone keyboard, then tap ${onward()}.`
      : 'Use the phone keyboard’s microphone. Text appears on the monitor as it’s entered.');
  };
  if (!window.isSecureContext || !Recognition) { useKeyboard(); return; }
  const recognition = new Recognition();
  recognition.lang = navigator.language;
  recognition.onstart = () => { button.classList.add('listening'); feedback('Listening…'); };
  recognition.onresult = event => {
    field.value = event.results[0][0].transcript.slice(0, field.maxLength);
    field.dispatchEvent(new Event('input', { bubbles: true }));
    if (onward) feedback(`Review the transcript, then tap ${onward()}.`);
  };
  recognition.onerror = useKeyboard;
  recognition.onend = () => button.classList.remove('listening');
  try { recognition.start(); } catch { useKeyboard(); }
}

microphone.addEventListener('click', () => dictate(microphone, voiceInput, voiceMessage, () => 'Run'));
const keyboardMic = document.getElementById('keyboard-mic');
keyboardMic.addEventListener('click', () => {
  dictate(keyboardMic, keyboardText, text => {
    inputFeedback.classList.remove('error');
    inputFeedback.textContent = text;
  });
});

document.getElementById('agent-stop').addEventListener('click', async () => {
  try {
    const data = await api('/api/command', { action: 'agent_stop' });
    watchAgent(data.task);
  } catch (error) { voiceMessage(error.message, true); }
});

document.getElementById('provider').addEventListener('change', event => {
  const local = event.target.value === 'local';
  document.getElementById('key-field').hidden = local;
  document.getElementById('model-id').value = local ? 'qwen3-vl:2b' : '~google/gemini-flash-latest';
});

document.getElementById('model-form').addEventListener('submit', async event => {
  event.preventDefault();
  const keyField = document.getElementById('model-key');
  try {
    const data = await api('/api/command', {
      action: 'configure_model', provider: document.getElementById('provider').value,
      model: document.getElementById('model-id').value, key: keyField.value.trim(),
    });
    keyField.value = '';
    document.getElementById('model-feedback').textContent = data.message;
    updateDevice(await api('/api/status'));
  } catch (error) { document.getElementById('model-feedback').textContent = error.message; }
});

document.getElementById('pair-form').addEventListener('submit', event => {
  event.preventDefault();
  code = document.getElementById('pair-code').value.trim().toLowerCase();
  connect();
});

document.getElementById('search-form').addEventListener('submit', event => {
  event.preventDefault();
  if (!query.value.trim()) return;
  query.blur();
  command('search', { query: query.value.trim() });
});

document.getElementById('address-form').addEventListener('submit', event => {
  event.preventDefault();
  const address = document.getElementById('address');
  if (!address.value.trim()) return;
  address.blur();
  command('open_url', { url: address.value.trim() });
});

document.getElementById('play-search').addEventListener('click', () => {
  if (!query.value.trim()) { query.focus(); return; }
  query.blur();
  command('play_video', { query: query.value.trim() });
});

displaySelect.addEventListener('change', async () => {
  if (await command('select_display', { display_id: displaySelect.value })) {
    settings.close();
    try { updateDevice(await api('/api/status')); } catch (error) { message(error.message, true); }
  }
});

for (const button of document.querySelectorAll('[data-action]')) {
  button.addEventListener('click', () => command(button.dataset.action));
}

const viewButtons = document.querySelectorAll('[data-view]');
function selectView(view) {
  for (const item of viewButtons) {
    const active = item.dataset.view === view;
    item.setAttribute('aria-pressed', String(active));
    document.getElementById(item.dataset.view).hidden = !active;
  }
  inputFeedback.textContent = '';
  message('');
}
for (const button of viewButtons) {
  button.addEventListener('click', () => {
    if (button.dataset.view !== 'keyboard-view' && !document.getElementById('keyboard-view').hidden) syncTyping();
    selectView(button.dataset.view);
    if (button.dataset.view === 'keyboard-view') keyboardText.focus({ preventScroll: true });
  });
}

settingsOpen.addEventListener('click', () => settings.showModal());

disconnect.addEventListener('click', () => {
  clearTimeout(agentPoll);
  clearTimeout(pointerTimer);
  pointerTimer = undefined;
  pendingX = pendingY = 0;
  pendingWheel = pendingZoom = 0;
  if (multiFrame !== undefined) cancelAnimationFrame(multiFrame);
  multiFrame = undefined;
  fingers.clear();
  gesture = undefined;
  resetTyping();
  setBrowserField(null);
  inputFeedback.textContent = '';
  code = '';
  pairingStorage('');
  settings.close();
  if (preview) {
    code = 'preview';
    connect();
    return;
  }
  document.getElementById('pair-code').value = '';
  showPaired(false);
  message('');
});

if (code) connect();
setInterval(async () => {
  if (controls.hidden || !code) return;
  try { updateDevice(await api('/api/status')); } catch (error) { message(error.message, true); }
}, 3000);
