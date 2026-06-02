let sdFiles    = [];
let btnConfig  = [];
let wifiList   = [];

// ── Nav ───────────────────────────────────────────────────────────────────────
function goTab(el, name) {
  document.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
  document.querySelectorAll('nav button').forEach(b => b.classList.remove('active'));
  document.getElementById('tab-' + name).classList.add('active');
  el.classList.add('active');
  if (name === 'files')    loadFiles();
  if (name === 'wifi')     loadStatus();
}

// ── Toast ─────────────────────────────────────────────────────────────────────
let toastTimer;
function toast(msg, type = '') {
  const el = document.getElementById('toast');
  el.textContent = msg;
  el.className = 'toast show' + (type ? ' ' + type : '');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.remove('show'), 2600);
}

// ── Buttons tab ───────────────────────────────────────────────────────────────
function renderButtons() {
  const n = btnConfig.length;
  if (!n) { document.getElementById('btnRows').innerHTML = '<div class="empty">Loading…</div>'; return; }
  document.getElementById('btnRows').innerHTML = Array.from({length: n}, (_, i) => {
    const b    = btnConfig[i] || {};
    const cur  = b.file  || '';
    const gain = b.gain  != null ? b.gain  : 1.0;
    const loop = b.loop  != null ? b.loop  : true;
    const gainPct = Math.round(gain * 100);
    const opts = ['<option value="">— none —</option>',
      ...sdFiles.map(f => `<option value="${f.name}"${f.name===cur?' selected':''}>${f.name}</option>`),
      ...(cur && !sdFiles.find(f=>f.name===cur) ? [`<option value="${cur}" selected>${cur} ⚠</option>`] : [])
    ].join('');
    return `<div class="btn-block" id="bblock${i}">
      <div class="btn-row" id="brow${i}">
        <div class="play-dot" id="pdot${i}"></div>
        <span class="btn-label">Button ${i+1}</span>
        <select id="bs${i}">${opts}</select>
        <button class="chevron" id="chev${i}" onclick="toggleExtras(${i})" title="Volume &amp; loop">▼</button>
      </div>
      <div class="btn-extras" id="bex${i}">
        <span class="vol-label">Vol</span>
        <input type="range" class="vol-slider" id="bvol${i}" min="0" max="200" step="5" value="${gainPct}"
               oninput="document.getElementById('bvolv${i}').textContent=this.value+'%'">
        <span class="vol-val" id="bvolv${i}">${gainPct}%</span>
        <label class="loop-label">
          <span class="toggle">
            <input type="checkbox" id="bloop${i}"${loop?' checked':''}>
            <span class="toggle-track"></span>
          </span>
          Loop
        </label>
      </div>
    </div>`;
  }).join('');
}

function toggleExtras(i) {
  const el  = document.getElementById('bex'  + i);
  const btn = document.getElementById('chev' + i);
  const open = el.classList.toggle('open');
  btn.textContent = open ? '▲' : '▼';
}

async function saveButtons() {
  const payload = Array.from({length: btnConfig.length}, (_, i) => ({
    file: document.getElementById('bs'   + i)?.value   || '',
    gain: (parseInt(document.getElementById('bvol' + i)?.value  || 100)) / 100,
    loop: document.getElementById('bloop' + i)?.checked ?? true,
  }));
  const r = await fetch('/api/config/buttons', {
    method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify(payload)
  });
  if (r.ok) { btnConfig = payload; toast('Saved!', 'ok'); }
  else toast('Save failed', 'err');
}

// ── State polling (active/selected button, handset) ───────────────────────────
async function pollState() {
  try {
    const d = await fetch('/api/state').then(r => r.json());
    const active   = d.activeButton;
    const selected = d.selectedButton;
    const up       = d.handsetUp;

    document.getElementById('handsetIcon').classList.toggle('up', up);

    for (let i = 0; i < btnConfig.length; i++) {
      const row  = document.getElementById('brow' + i);
      const dot  = document.getElementById('pdot' + i);
      if (!row || !dot) continue;
      row.classList.toggle('playing',  i === active);
      row.classList.toggle('selected', i === selected && i !== active);
      dot.className = 'play-dot' +
        (i === active   ? ' playing-dot'  :
         i === selected ? ' selected-dot' : '');
    }
  } catch {}
}
setInterval(pollState, 500);

// ── Files tab ─────────────────────────────────────────────────────────────────
async function loadFiles() {
  try {
    sdFiles = await fetch('/api/files').then(r => r.json());
    renderFiles();
    renderButtons();
    populateTestFiles(sdFiles);
  } catch { toast('Could not load file list', 'err'); }
}

function renderFiles() {
  const el = document.getElementById('fileList');
  el.innerHTML = sdFiles.length
    ? sdFiles.map(f => `
        <div class="file-row">
          <span class="file-name">${f.name}</span>
          <span class="file-size">${fmtSize(f.size)}</span>
          <button class="btn btn-danger" onclick="deleteFile('${f.name}')">Del</button>
        </div>`).join('')
    : '<div class="empty">No .wav files in /audio/ yet</div>';
}

function fmtSize(b) { return b>=1048576 ? (b/1048576).toFixed(1)+'M' : (b/1024).toFixed(0)+'K'; }

async function deleteFile(name) {
  if (!confirm('Delete ' + name + '?')) return;
  await fetch('/api/files?name=' + encodeURIComponent(name), {method:'DELETE'});
  toast(name + ' deleted', 'ok');
  loadFiles();
}

function startUpload(file) {
  if (!file) return;
  if (!file.name.match(/\.wav$/i)) { toast('Only .wav files', 'err'); return; }
  const prog = document.getElementById('prog'), status = document.getElementById('uploadStatus');
  prog.style.display = 'block'; prog.value = 0; status.textContent = 'Preparing…';
  const xhr = new XMLHttpRequest();
  xhr.upload.onprogress = e => {
    if (!e.lengthComputable) return;
    prog.value = e.loaded / e.total * 100;
    status.textContent = `Uploading… ${fmtSize(e.loaded)} / ${fmtSize(e.total)}`;
  };
  xhr.onload = () => {
    prog.style.display = 'none'; status.textContent = '';
    if (xhr.status === 200) { toast('Upload complete: ' + file.name, 'ok'); loadFiles(); }
    else toast('Upload failed', 'err');
  };
  xhr.onerror = () => { prog.style.display = 'none'; toast('Upload error', 'err'); };
  const fd = new FormData(); fd.append('file', file, file.name);
  xhr.open('POST', '/api/files/upload'); xhr.send(fd);
}

const dz = document.getElementById('dropZone');
dz.addEventListener('dragover', e => { e.preventDefault(); dz.classList.add('drag'); });
['dragleave','dragend'].forEach(ev => dz.addEventListener(ev, () => dz.classList.remove('drag')));
dz.addEventListener('drop', e => { e.preventDefault(); dz.classList.remove('drag'); startUpload(e.dataTransfer.files[0]); });

// ── Settings tab ──────────────────────────────────────────────────────────────

// Live settings: all updates debounced and sent immediately to MCU
let gainDebounce, fadeDebounce;

function onGainSlider(el) {
  document.getElementById('gainVal').textContent = parseFloat(el.value).toFixed(2);
  clearTimeout(gainDebounce);
  gainDebounce = setTimeout(() => onSettingChange(), 80);
}

function onSettingChange() {
  clearTimeout(fadeDebounce);
  fadeDebounce = setTimeout(() => {
    const obj = {
      masterGain: parseFloat(document.getElementById('masterGain').value),
      startDelay: parseInt(document.getElementById('startDelay').value),
      fadeInMs: parseInt(document.getElementById('fadeInMs').value),
      fadeOutMs: parseInt(document.getElementById('fadeOutMs').value)
    };
    fetch('/api/settings', {
      method: 'POST', headers: {'Content-Type':'application/json'},
      body: JSON.stringify(obj)
    });
  }, 200);
}

let activeTestId = null;

async function testAudio(type, freq) {
  const body = freq ? {type, freq} : {type};
  await fetch('/api/test', {
    method: 'POST', headers: {'Content-Type':'application/json'},
    body: JSON.stringify(body)
  });

  if (type === 'stop') { stopProgressPolling(); resetScrub(); }

  // Work out which button ID is now active
  const newId = type === 'stop' ? null
    : type === 'noise' ? 'test-noise'
    : `test-tone-${freq}`;

  activeTestId = newId;

  // Reset all test buttons to secondary
  ['test-tone-1000','test-tone-440','test-noise'].forEach(id => {
    const btn = document.getElementById(id);
    if (!btn) return;
    btn.classList.remove('btn-primary');
    btn.classList.add('btn-secondary');
  });

  // Highlight the active one
  if (newId) {
    const active = document.getElementById(newId);
    if (active) {
      active.classList.remove('btn-secondary');
      active.classList.add('btn-primary');
    }
  }

  // Update status text
  const labels = {'test-tone-1000':'1kHz tone', 'test-tone-440':'440Hz tone', 'test-noise':'white noise'};
  const status = document.getElementById('testStatus');
  if (status) {
    status.textContent = newId
      ? `Playing ${labels[newId]} — adjust Volume slider to set level.`
      : 'Use with the Volume slider above to set gain before wiring the phone.';
  }
}

// ── File playback ─────────────────────────────────────────────────────────────

let progressTimer = null;
let currentFileSize = 0;
let currentByteRate = 44100;
let isScrubbing = false;

function populateTestFiles(files) {
  const sel = document.getElementById('testFileSelect');
  if (!sel) return;
  const current = sel.value;
  sel.innerHTML = '<option value="">— select file —</option>' +
    files.map(f => `<option value="${f.name}"${f.name===current?' selected':''}>${f.name}</option>`).join('');
}

async function playTestFileBtn() {
  const sel = document.getElementById('testFileSelect');
  if (!sel || !sel.value) { toast('Select a file first', 'err'); return; }
  const btn = document.getElementById('test-file-play');
  if (btn) { btn.classList.remove('btn-secondary'); btn.classList.add('btn-primary'); }
  await fetch(`/api/test/file?name=${encodeURIComponent(sel.value)}`, { method: 'POST' });
  currentFileSize = 0;
  startProgressPolling();
}

function startProgressPolling() {
  stopProgressPolling();
  progressTimer = setInterval(pollProgress, 500);
}

function stopProgressPolling() {
  if (progressTimer) { clearInterval(progressTimer); progressTimer = null; }
}

async function pollProgress() {
  try {
    const p = await fetch('/api/test/status').then(r => r.json());
    if (!p.playing) { stopProgressPolling(); resetScrub(); return; }
    currentFileSize = p.size;
    if (p.byteRate > 0) currentByteRate = p.byteRate;
    if (!isScrubbing && p.size > 0) {
      const pct = p.pos / p.size;
      document.getElementById('testScrub').value = Math.round(pct * 1000);
      document.getElementById('testTimePos').textContent = formatTime(p.pos, currentByteRate);
      document.getElementById('testTimeDur').textContent = formatTime(p.size, currentByteRate);
    }
  } catch {}
}

function onScrub(el) {
  isScrubbing = true;
  if (currentFileSize > 0) {
    const targetPos = Math.round((el.value / 1000) * currentFileSize);
    document.getElementById('testTimePos').textContent = formatTime(targetPos, currentByteRate);
  }
  clearTimeout(onScrub._t);
  onScrub._t = setTimeout(() => {
    if (currentFileSize > 0) {
      const targetPos = Math.round((el.value / 1000) * currentFileSize);
      fetch(`/api/test/seek?pos=${targetPos}`, { method: 'POST' });
    }
    isScrubbing = false;
  }, 150);
}

function resetScrub() {
  document.getElementById('testScrub').value = 0;
  document.getElementById('testTimePos').textContent = '0:00';
  document.getElementById('testTimeDur').textContent = '0:00';
  const btn = document.getElementById('test-file-play');
  if (btn) { btn.classList.remove('btn-primary'); btn.classList.add('btn-secondary'); }
}

function formatTime(bytes, byteRate) {
  const rate = byteRate || 44100;
  const secs = Math.max(0, bytes - 44) / rate;
  const m = Math.floor(secs / 60), s = Math.floor(secs % 60);
  return `${m}:${s.toString().padStart(2,'0')}`;
}

async function loadSettings() {
  try {
    const s = await fetch('/api/settings').then(r => r.json());
    const g = document.getElementById('masterGain');
    g.value = s.masterGain;
    document.getElementById('gainVal').textContent = parseFloat(s.masterGain).toFixed(2);
    document.getElementById('startDelay').value = s.startDelay;
    const fi = document.getElementById('fadeInMs');
    fi.value = s.fadeInMs;
    document.getElementById('fadeInVal').textContent = s.fadeInMs + 'ms';
    const fo = document.getElementById('fadeOutMs');
    fo.value = s.fadeOutMs;
    document.getElementById('fadeOutVal').textContent = s.fadeOutMs + 'ms';
  } catch { toast('Could not load settings', 'err'); }
}

async function saveSettings() {
  const payload = {
    masterGain: parseFloat(document.getElementById('masterGain').value),
    startDelay: parseInt(document.getElementById('startDelay').value),
    fadeInMs:   parseFloat(document.getElementById('fadeInMs').value),
    fadeOutMs:  parseFloat(document.getElementById('fadeOutMs').value),
  };
  const r = await fetch('/api/settings', {
    method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify(payload)
  });
  toast(r.ok ? 'Settings saved!' : 'Save failed', r.ok ? 'ok' : 'err');
}

// ── WiFi tab ──────────────────────────────────────────────────────────────────
async function loadStatus() {
  try {
    const d = await fetch('/api/status').then(r => r.json());
    document.getElementById('dot').className = 'dot' + (d.connected ? ' on' : '');
    document.getElementById('staLabel').textContent = d.connected ? d.sta_ssid : '';
    document.getElementById('statusBlock').innerHTML = `
      <div class="info-pair"><span class="info-key">Hostname</span>
        <span><a href="http://themillphone.local" style="color:#e0e0e0">themillphone.local</a></span></div>
      <div class="info-pair"><span class="info-key">AP Network</span><span>The Mill Phone</span></div>
      <div class="info-pair"><span class="info-key">AP Address</span><span>http://${d.ap_ip}</span></div>
      <div class="info-pair"><span class="info-key">WiFi</span>
        <span>${d.connected ? '&#10003; '+d.sta_ssid : 'Not connected'}</span></div>
      ${d.connected ? `<div class="info-pair"><span class="info-key">Local IP</span><span>http://${d.sta_ip}</span></div>` : ''}
    `;
  } catch {}
  try {
    const d = await fetch('/api/config').then(r => r.json());
    wifiList = d.wifi || [];
    document.getElementById('wifiList').innerHTML = wifiList.length
      ? wifiList.map(n => `
          <div class="wifi-row">
            <span class="wifi-name">${n.ssid}</span>
            <button class="btn btn-danger" onclick="removeWifi('${n.ssid}')">Remove</button>
          </div>`).join('')
      : '<div class="empty">No saved networks</div>';
  } catch {}
}

async function addWifi() {
  const ssid = document.getElementById('newSsid').value.trim();
  const pass = document.getElementById('newPass').value;
  if (!ssid) { toast('Enter a network name', 'err'); return; }
  const r = await fetch('/api/wifi', {
    method:'POST', headers:{'Content-Type':'application/json'},
    body: JSON.stringify({action:'add', ssid, password: pass})
  });
  if (r.ok) {
    document.getElementById('newSsid').value = '';
    document.getElementById('newPass').value = '';
    toast('Added ' + ssid + ' — connecting…', 'ok');
    setTimeout(loadStatus, 2000);
  } else toast('Failed', 'err');
}

async function removeWifi(ssid) {
  await fetch('/api/wifi', {method:'POST', headers:{'Content-Type':'application/json'},
    body: JSON.stringify({action:'remove', ssid})});
  toast(ssid + ' removed', 'ok');
  loadStatus();
}

// ── Init ──────────────────────────────────────────────────────────────────────
async function loadAll() {
  try {
    const [cfg, files, sets] = await Promise.all([
      fetch('/api/config').then(r => r.json()),
      fetch('/api/files').then(r => r.json()),
      fetch('/api/settings').then(r => r.json())
    ]);
    btnConfig = cfg.buttons || [];
    wifiList  = cfg.wifi    || [];
    sdFiles   = files;

    // Populate settings form
    document.getElementById('masterGain').value = sets.masterGain;
    document.getElementById('gainVal').textContent = parseFloat(sets.masterGain).toFixed(2);
    document.getElementById('startDelay').value = sets.startDelay;
    document.getElementById('fadeInMs').value = sets.fadeInMs;
    document.getElementById('fadeInVal').textContent = sets.fadeInMs + 'ms';
    document.getElementById('fadeOutMs').value = sets.fadeOutMs;
    document.getElementById('fadeOutVal').textContent = sets.fadeOutMs + 'ms';

    renderButtons();
    renderFiles();
    populateTestFiles(sdFiles);
  } catch { toast('Could not reach device', 'err'); }
  loadStatus();
}

loadAll();
setInterval(loadStatus, 15000);
