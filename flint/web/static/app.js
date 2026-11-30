// ── Auth helpers ──
function getToken() {
  return localStorage.getItem('flint_session');
}

function authFetch(url, opts) {
  opts = opts || {};
  opts.headers = opts.headers || {};
  const token = getToken();
  if (token) opts.headers['Authorization'] = 'Bearer ' + token;
  return fetch(url, opts).then(r => {
    if (r.status === 401 || r.status === 403) {
      localStorage.removeItem('flint_session');
      location.href = '/login.html';
    }
    return r;
  });
}

function wsUrl(path) {
  const token = getToken();
  const sep = path.includes('?') ? '&' : '?';
  return `ws://${location.host}${path}${token ? sep + 'token=' + token : ''}`;
}

async function logout() {
  // Auth endpoints live on the aiohttp port (the WS server can't handle POST).
  // Best-effort token revocation; clear local session regardless of outcome.
  try {
    const pd = await (await fetch('/api/auth/port')).json();
    if (pd.port) {
      await fetch(`http://${location.hostname}:${pd.port}/api/auth/logout`, {
        method: 'POST',
        headers: { 'Authorization': 'Bearer ' + getToken() },
      });
    }
  } catch (e) { /* best effort */ }
  localStorage.removeItem('flint_session');
  document.cookie = 'session=; path=/; max-age=0';
  location.href = '/login.html';
}

const logoutBtn = document.getElementById('logout-btn');
if (logoutBtn) logoutBtn.addEventListener('click', logout);

// ── Clock ──
function updateClock() {
  const now = new Date();
  const h = String(now.getHours()).padStart(2,'0');
  const m = String(now.getMinutes()).padStart(2,'0');
  document.getElementById('clock').textContent = h + ':' + m;
}
updateClock();
setInterval(updateClock, 1000);

// ── Tabs ──
document.querySelectorAll('.tab').forEach(tab => {
  tab.addEventListener('click', () => {
    document.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
    document.querySelectorAll('.tab-panel').forEach(p => p.classList.remove('active'));
    tab.classList.add('active');
    document.getElementById('panel-' + tab.dataset.tab).classList.add('active');
    if (tab.dataset.tab === 'terminal' && term) {
      fitAddon.fit();
    }
  });
});

// ── Screen WebSocket ──
const screen   = document.getElementById('screen');
const connDot  = document.getElementById('conn-dot');
const statusLive = document.getElementById('status-live');

const _logicalW = 320;
const _logicalH = 170;

// CSS renders the canvas at 640px wide (2× logical). We need the canvas backing
// store to match the physical pixels: css_width * DPR.
function _screenScale() {
  const cssW = screen.getBoundingClientRect().width || 640;
  const DPR  = window.devicePixelRatio || 1;
  return Math.max(1, Math.round((cssW / _logicalW) * DPR));
}

let _currentScale = 0;

function setupCanvas() {
  const scale = _screenScale();
  if (scale === _currentScale) return scale;
  _currentScale = scale;
  screen.width  = _logicalW * scale;
  screen.height = _logicalH * scale;
  const ctx = screen.getContext('2d');
  ctx.imageSmoothingEnabled = false;
  return scale;
}
setupCanvas();
window.addEventListener('resize', () => {
  const newScale = _screenScale();
  if (newScale !== _currentScale) reconnect();
});

let ws = null;
let reconnectTimer = null;

function setLive(live) {
  if (live) {
    screen.classList.add('live');
    connDot.textContent = '●';
    connDot.classList.add('live');
    statusLive.textContent = '● LIVE';
    statusLive.classList.add('live');
  } else {
    screen.classList.remove('live');
    connDot.textContent = '○';
    connDot.classList.remove('live');
    statusLive.textContent = '○ ---';
    statusLive.classList.remove('live');
  }
}

function reconnect() {
  if (ws) { ws.close(); ws = null; }
  if (reconnectTimer) { clearTimeout(reconnectTimer); reconnectTimer = null; }
  connect();
}

function connect() {
  if (ws) return;
  const scale = setupCanvas();
  const wsPath = scale > 1 ? `/ws/screen?scale=${scale}` : '/ws/screen';
  ws = new WebSocket(wsUrl(wsPath));
  ws.binaryType = 'arraybuffer';

  ws.onopen = () => {
    setLive(true);
    if (reconnectTimer) { clearTimeout(reconnectTimer); reconnectTimer = null; }
  };

  ws.onmessage = (e) => {
    const blob = new Blob([e.data], {type: 'image/jpeg'});
    createImageBitmap(blob).then(bmp => {
      screen.getContext('2d').drawImage(bmp, 0, 0, screen.width, screen.height);
      bmp.close();
    });
  };

  ws.onclose = () => { ws = null; setLive(false); scheduleReconnect(); };
  ws.onerror = () => { ws = null; setLive(false); scheduleReconnect(); };
}

function scheduleReconnect() {
  if (reconnectTimer) return;
  reconnectTimer = setTimeout(() => { reconnectTimer = null; connect(); }, 3000);
}

connect();

// ── Keyboard input (device panel only) ──
document.addEventListener('keydown', (e) => {
  if (document.getElementById('panel-terminal').classList.contains('active')) return;
  if (!ws || ws.readyState !== WebSocket.OPEN) return;
  const map = {
    ArrowUp:'UP', ArrowDown:'DOWN', ArrowLeft:'LEFT', ArrowRight:'RIGHT',
    Enter:'OK', Escape:'BACK', Backspace:'BACKSPACE', Tab:'TAB'
  };
  // Printable keys are sent as-is: the server-side input filter turns
  // 4–8 into action slots, h into Help and f/x/z/c into arrows only when
  // no text field is being edited — exactly like the device (ADR-0022).
  const key = map[e.key];
  if (key) { e.preventDefault(); ws.send(key); }
  else if (e.key.length === 1) { ws.send(e.key); }
});

// ── D-Pad and function buttons ──
document.querySelectorAll('.btn[data-key], .btn-fn[data-key]').forEach(btn => {
  btn.addEventListener('click', () => {
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(btn.dataset.key);
    }
  });
});

// ── Status bar ──
function formatUptime(seconds) {
  const h = String(Math.floor(seconds / 3600)).padStart(2,'0');
  const m = String(Math.floor((seconds % 3600) / 60)).padStart(2,'0');
  const s = String(seconds % 60).padStart(2,'0');
  return h + ':' + m + ':' + s;
}

function fetchStatus() {
  authFetch('/api/status')
    .then(r => r.json())
    .then(data => {
      document.getElementById('status-version').textContent = 'v' + (data.version || '--');
      document.getElementById('status-tools').textContent = data.tool_count + ' tools';
      document.getElementById('status-uptime').textContent = 'uptime ' + formatUptime(data.uptime);
    })
    .catch(() => {});
}

fetchStatus();
setInterval(fetchStatus, 5000);

// ── Terminal ──
const FitAddon = window.FitAddon ? window.FitAddon.FitAddon : null;
const term = new Terminal({
  theme: {
    background: '#000000',
    foreground: '#A8AEBF',
    cursor: '#00FFCC',
    cursorAccent: '#000000',
    selectionBackground: 'rgba(0,255,204,0.2)',
    black: '#070810', red: '#FF5555', green: '#00FF9D',
    yellow: '#FFD700', blue: '#5F87FF', magenta: '#FF79C6',
    cyan: '#00FFCC', white: '#A8AEBF',
    brightBlack: '#3A3C54', brightRed: '#FF6E6E',
    brightGreen: '#69FF94', brightYellow: '#FFFFA5',
    brightBlue: '#8BE9FD', brightMagenta: '#FF92DF',
    brightCyan: '#A4FFFF', brightWhite: '#FFFFFF',
  },
  fontFamily: "'JetBrains Mono', monospace",
  fontSize: 12,
  cursorBlink: true,
  allowTransparency: false,
});

let fitAddon = null;
if (FitAddon) {
  fitAddon = new FitAddon();
  term.loadAddon(fitAddon);
}

term.open(document.getElementById('term-wrap'));
if (fitAddon) fitAddon.fit();

let shellWs = null;
const connectBtn = document.getElementById('term-connect-btn');
const termStatus = document.getElementById('term-status');

function termSetConnected(connected) {
  if (connected) {
    connectBtn.textContent = 'DISCONNECT';
    connectBtn.classList.add('connected');
    termStatus.textContent = '● connected';
    termStatus.classList.add('connected');
  } else {
    connectBtn.textContent = 'CONNECT';
    connectBtn.classList.remove('connected');
    termStatus.textContent = '○ disconnected';
    termStatus.classList.remove('connected');
  }
}

function termConnect() {
  if (shellWs) return;
  shellWs = new WebSocket(wsUrl('/ws/shell'));
  shellWs.binaryType = 'arraybuffer';

  shellWs.onopen = () => {
    termSetConnected(true);
    if (fitAddon) fitAddon.fit();
    shellWs.send(JSON.stringify({ cols: term.cols, rows: term.rows }));
  };

  shellWs.onmessage = (e) => {
    if (e.data instanceof ArrayBuffer) {
      term.write(new Uint8Array(e.data));
    } else {
      term.write(e.data);
    }
  };

  shellWs.onclose = () => { shellWs = null; termSetConnected(false); };
  shellWs.onerror = () => { shellWs = null; termSetConnected(false); };
}

function termDisconnect() {
  if (shellWs) {
    shellWs.close();
    shellWs = null;
  }
  termSetConnected(false);
}

connectBtn.addEventListener('click', () => {
  if (shellWs) termDisconnect();
  else termConnect();
});

term.onData(data => {
  if (shellWs && shellWs.readyState === WebSocket.OPEN) {
    shellWs.send(data);
  }
});

window.addEventListener('resize', () => {
  if (fitAddon) {
    fitAddon.fit();
    if (shellWs && shellWs.readyState === WebSocket.OPEN) {
      shellWs.send(JSON.stringify({ cols: term.cols, rows: term.rows }));
    }
  }
});

term.onResize(({ cols, rows }) => {
  if (shellWs && shellWs.readyState === WebSocket.OPEN) {
    shellWs.send(JSON.stringify({ cols, rows }));
  }
});

// ── Sysmon ──
const sysmonHeader = document.getElementById('sysmon-header');
const sysmonBody   = document.getElementById('sysmon-body');
const sysmonToggle = document.getElementById('sysmon-toggle');
let sysmonOpen = true;

sysmonHeader.addEventListener('click', () => {
  sysmonOpen = !sysmonOpen;
  sysmonBody.classList.toggle('collapsed', !sysmonOpen);
  sysmonToggle.textContent = sysmonOpen ? '▾' : '▸';
});

function setBar(barId, pct) {
  const bar = document.getElementById(barId);
  if (!bar) return;
  const p = Math.max(0, Math.min(100, pct ?? 0));
  bar.style.width = p + '%';
  bar.classList.remove('warn', 'crit');
  if (p >= 90) bar.classList.add('crit');
  else if (p >= 70) bar.classList.add('warn');
}

function fmt(v, suffix, dec) {
  return v != null ? v.toFixed(dec ?? 0) + suffix : '--';
}

function fetchSysinfo() {
  authFetch('/api/sysinfo')
    .then(r => r.json())
    .then(d => {
      setBar('bar-cpu',  d.cpu_percent);
      document.getElementById('val-cpu').textContent =
        fmt(d.cpu_percent, '%', 1);

      const tempPct = d.cpu_temp != null ? (d.cpu_temp / 100) * 100 : null;
      setBar('bar-temp', tempPct);
      document.getElementById('val-temp').textContent =
        d.cpu_temp != null ? d.cpu_temp.toFixed(1) + ' °C' : '--';

      setBar('bar-mem', d.mem_percent);
      if (d.mem_used_mb != null && d.mem_total_mb != null) {
        document.getElementById('val-mem').textContent =
          d.mem_used_mb + ' / ' + d.mem_total_mb + ' MB';
      } else {
        document.getElementById('val-mem').textContent = fmt(d.mem_percent, '%', 1);
      }

      setBar('bar-disk', d.disk_percent);
      if (d.disk_used_gb != null && d.disk_total_gb != null) {
        document.getElementById('val-disk').textContent =
          d.disk_used_gb.toFixed(1) + ' / ' + d.disk_total_gb.toFixed(1) + ' GB';
      } else {
        document.getElementById('val-disk').textContent = fmt(d.disk_percent, '%', 1);
      }

      const loadPct = d.load_avg != null ? Math.min(d.load_avg * 50, 100) : null;
      setBar('bar-load', loadPct);
      document.getElementById('val-load').textContent = fmt(d.load_avg, '', 2);

      document.getElementById('val-uptime').textContent =
        d.uptime != null ? formatUptime(d.uptime) : '--';

      const ifEl = document.getElementById('val-ifaces');
      if (d.interfaces && d.interfaces.length > 0) {
        ifEl.innerHTML = 'NET: ' + d.interfaces.map(i =>
          `<span class="sm-iface-entry">${i.name} ${i.ip}</span>`
        ).join('  ');
      } else {
        ifEl.textContent = '';
      }
    })
    .catch(() => {});
}

fetchSysinfo();
setInterval(fetchSysinfo, 4000);

// ── File Browser ──
let fileApiBase = '';
let fileCwd = '';

function fileApiFetch(path, opts) {
  opts = opts || {};
  opts.headers = opts.headers || {};
  const token = getToken();
  if (token) opts.headers['Authorization'] = 'Bearer ' + token;
  return fetch(fileApiBase + path, opts).then(r => {
    if (r.status === 401 || r.status === 403) {
      localStorage.removeItem('flint_session');
      location.href = '/login.html';
    }
    return r;
  });
}

function filesShowError(msg) {
  const banner = document.getElementById('files-error-banner');
  banner.textContent = msg;
  banner.style.display = msg ? '' : 'none';
}

function filesFormatSize(bytes) {
  if (bytes == null) return '';
  if (bytes < 1024) return bytes + ' B';
  if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KB';
  return (bytes / (1024 * 1024)).toFixed(1) + ' MB';
}

function filesFormatDate(ts) {
  if (!ts) return '';
  const d = new Date(ts * 1000);
  const mo = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'][d.getMonth()];
  return mo + ' ' + String(d.getDate()).padStart(2,'0') + ' ' + String(d.getHours()).padStart(2,'0') + ':' + String(d.getMinutes()).padStart(2,'0');
}

function filesLoad(path) {
  fileApiFetch(`/api/files?path=${encodeURIComponent(path)}`)
    .then(r => r.json())
    .then(data => {
      if (data.error) { filesShowError(data.error); return; }
      filesShowError('');
      fileCwd = path;
      document.getElementById('files-breadcrumb').textContent = fileCwd;
      filesRender(data);
    })
    .catch(err => filesShowError('Failed to load: ' + err));
}

function filesRender(entries) {
  const tbody = document.getElementById('files-tbody');
  tbody.innerHTML = '';
  entries.forEach(entry => {
    const tr = document.createElement('tr');

    const tdIcon = document.createElement('td');
    tdIcon.textContent = entry.is_dir ? '📁' : '📄';
    tr.appendChild(tdIcon);

    const tdName = document.createElement('td');
    if (entry.name === '..') {
      const btn = document.createElement('button');
      btn.className = 'files-name-link files-name-dir';
      btn.textContent = '..';
      btn.onclick = () => filesNavigateUp();
      tdName.appendChild(btn);
    } else if (entry.is_dir) {
      const btn = document.createElement('button');
      btn.className = 'files-name-link files-name-dir';
      btn.textContent = entry.name + '/';
      const entryPath = fileCwd.replace(/\/+$/, '') + '/' + entry.name;
      btn.onclick = () => filesLoad(entryPath);
      tdName.appendChild(btn);
    } else {
      const span = document.createElement('span');
      span.className = 'files-name-link';
      span.textContent = entry.name;
      span.title = 'Double-click to rename';
      span.ondblclick = () => filesStartRename(span, entry.name);
      tdName.appendChild(span);
    }
    tr.appendChild(tdName);

    const tdSize = document.createElement('td');
    tdSize.className = 'files-col-size';
    tdSize.textContent = entry.is_dir ? '' : filesFormatSize(entry.size);
    tr.appendChild(tdSize);

    const tdDate = document.createElement('td');
    tdDate.className = 'files-col-date';
    tdDate.textContent = filesFormatDate(entry.mtime);
    tr.appendChild(tdDate);

    const tdAct = document.createElement('td');
    tdAct.className = 'files-col-actions';
    if (entry.name !== '..') {
      if (!entry.is_dir) {
        const dlBtn = document.createElement('button');
        dlBtn.className = 'files-action-btn';
        dlBtn.title = 'Download';
        dlBtn.textContent = '↓';
        const fullPath = fileCwd.replace(/\/+$/, '') + '/' + entry.name;
        dlBtn.onclick = () => {
          const dlToken = getToken();
          const dlUrl = `${fileApiBase}/api/files/download?path=${encodeURIComponent(fullPath)}` +
            (dlToken ? '&token=' + encodeURIComponent(dlToken) : '');
          window.location = dlUrl;
        };
        tdAct.appendChild(dlBtn);
      }
      const delBtn = document.createElement('button');
      delBtn.className = 'files-action-btn del';
      delBtn.title = 'Delete';
      delBtn.textContent = '✕';
      const fullPath = fileCwd.replace(/\/+$/, '') + '/' + entry.name;
      delBtn.onclick = () => filesDelete(fullPath, entry.name);
      tdAct.appendChild(delBtn);
    }
    tr.appendChild(tdAct);

    tbody.appendChild(tr);
  });
}

function filesNavigateUp() {
  if (!fileCwd || fileCwd === '/') return;
  const parent = fileCwd.replace(/\/[^/]+\/?$/, '') || '/';
  filesLoad(parent);
}

function filesDelete(path, name) {
  if (!confirm('Delete "' + name + '"? This cannot be undone.')) return;
  fileApiFetch(`/api/files?path=${encodeURIComponent(path)}`, { method: 'DELETE' })
    .then(r => r.json())
    .then(data => {
      if (data.error) { filesShowError(data.error); return; }
      filesLoad(fileCwd);
    })
    .catch(err => filesShowError('Delete failed: ' + err));
}

function filesStartRename(span, oldName) {
  const input = document.createElement('input');
  input.className = 'files-name-input';
  input.value = oldName;
  span.parentNode.replaceChild(input, span);
  input.focus();
  input.select();

  const commit = () => {
    const newName = input.value.trim();
    if (!newName || newName === oldName) {
      input.parentNode.replaceChild(span, input);
      return;
    }
    const fromPath = fileCwd.replace(/\/+$/, '') + '/' + oldName;
    fileApiFetch(`/api/files/rename`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ from: fromPath, to: newName }),
    })
      .then(r => r.json())
      .then(data => {
        if (data.error) { filesShowError(data.error); input.parentNode.replaceChild(span, input); return; }
        filesLoad(fileCwd);
      })
      .catch(err => filesShowError('Rename failed: ' + err));
  };

  input.addEventListener('keydown', e => {
    if (e.key === 'Enter') { e.preventDefault(); commit(); }
    if (e.key === 'Escape') { input.parentNode.replaceChild(span, input); }
  });
  input.addEventListener('blur', () => {
    setTimeout(() => {
      if (document.body.contains(input)) input.parentNode.replaceChild(span, input);
    }, 150);
  });
}

document.getElementById('files-mkdir-btn').addEventListener('click', () => {
  const bar = document.getElementById('files-mkdir-bar');
  bar.style.display = '';
  const inp = document.getElementById('files-mkdir-input');
  inp.value = '';
  inp.focus();
});

document.getElementById('files-mkdir-cancel').addEventListener('click', () => {
  document.getElementById('files-mkdir-bar').style.display = 'none';
});

document.getElementById('files-mkdir-confirm').addEventListener('click', () => {
  const name = document.getElementById('files-mkdir-input').value.trim();
  if (!name) return;
  fileApiFetch(`/api/files/mkdir`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ path: fileCwd, name }),
  })
    .then(r => r.json())
    .then(data => {
      document.getElementById('files-mkdir-bar').style.display = 'none';
      if (data.error) { filesShowError(data.error); return; }
      filesLoad(fileCwd);
    })
    .catch(err => filesShowError('Mkdir failed: ' + err));
});

document.getElementById('files-mkdir-input').addEventListener('keydown', e => {
  if (e.key === 'Enter') document.getElementById('files-mkdir-confirm').click();
  if (e.key === 'Escape') document.getElementById('files-mkdir-cancel').click();
});

document.getElementById('files-up-btn').addEventListener('click', () => filesNavigateUp());

document.getElementById('files-upload-input').addEventListener('change', async function() {
  const files = Array.from(this.files);
  if (!files.length) return;
  const progress = document.getElementById('files-upload-progress');
  const bar = document.getElementById('files-upload-bar');
  const status = document.getElementById('files-upload-status');
  progress.style.display = '';

  for (let i = 0; i < files.length; i++) {
    const file = files[i];
    status.textContent = `${i + 1}/${files.length}: ${file.name}`;
    const fd = new FormData();
    fd.append('file', file);
    await new Promise((resolve) => {
      const xhr = new XMLHttpRequest();
      xhr.open('POST', `${fileApiBase}/api/files/upload?path=${encodeURIComponent(fileCwd)}`);
      const _tok = getToken();
      if (_tok) xhr.setRequestHeader('Authorization', 'Bearer ' + _tok);
      xhr.upload.onprogress = (e) => {
        if (e.lengthComputable) bar.style.width = Math.round(e.loaded / e.total * 100) + '%';
      };
      xhr.onload = () => {
        if (xhr.status !== 200) {
          try { filesShowError(JSON.parse(xhr.responseText).error || 'Upload failed'); } catch { filesShowError('Upload failed'); }
        }
        resolve();
      };
      xhr.onerror = () => { filesShowError('Upload error'); resolve(); };
      xhr.send(fd);
    });
  }

  bar.style.width = '0%';
  progress.style.display = 'none';
  this.value = '';
  filesLoad(fileCwd);
});

// ── CodeGotchi tab ──
let cgTabInited = false;
document.querySelectorAll('.tab').forEach(tab => {
  if (tab.dataset.tab === 'codegotchi') {
    tab.addEventListener('click', () => {
      if (!cgTabInited) {
        cgTabInited = true;
        const host = location.hostname;
        const port = location.port || '8080';
        const base = `http://${host}:${port}`;
        document.getElementById('cg-install-cmd').textContent =
          `curl ${base}/codegotchi/install.sh | bash`;
        document.getElementById('cg-uninstall-cmd').textContent =
          `curl ${base}/codegotchi/uninstall.sh | bash`;
      }
    }, true);
  }
});

document.querySelectorAll('.cg-copy-btn').forEach(btn => {
  btn.addEventListener('click', () => {
    const el = document.getElementById(btn.dataset.target);
    navigator.clipboard.writeText(el.textContent).then(() => {
      const orig = btn.textContent;
      btn.textContent = 'Copied!';
      setTimeout(() => { btn.textContent = orig; }, 1500);
    }).catch(() => {});
  });
});

let filesTabInited = false;
document.querySelectorAll('.tab').forEach(tab => {
  if (tab.dataset.tab === 'files') {
    tab.addEventListener('click', () => {
      if (!filesTabInited) {
        authFetch('/api/status')
          .then(r => r.json())
          .then(data => {
            fileApiBase = `http://${location.hostname}:${data.file_api_port}`;
            fileCwd = data.home_dir || '/';
            filesTabInited = true;
            filesLoad(fileCwd);
          })
          .catch(() => filesShowError('Could not connect to file API'));
      }
    }, true);
  }
});
