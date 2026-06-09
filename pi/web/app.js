let sdFiles    = [];
let btnConfig  = [];
let wifiList   = [];

// ── Nav ───────────────────────────────────────────────────────────────────────
function goTab(el, name) {
  document.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
  document.querySelectorAll('nav button').forEach(b => b.classList.remove('active'));
  document.getElementById('tab-' + name).classList.add('active');
  el.classList.add('active');
  if (name === 'files' || name === 'settings') loadFiles();
  if (name === 'wifi')     loadStatus();
  if (name === 'settings') startInputPolling();
  else                     stopInputPolling();
  if (name === 'wifi') _doScan(false);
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
    const missing = cur && !sdFiles.find(f => f.name === cur);
    const opts = ['<option value="">— none —</option>',
      ...sdFiles.map(f => `<option value="${f.name}"${f.name===cur?' selected':''}>${f.name}</option>`)
    ].join('');
    return `<div class="btn-block" id="bblock${i}">
      <div class="btn-row" id="brow${i}">
        <div class="play-dot" id="pdot${i}"></div>
        <span class="btn-label">Button ${i+1}</span>
        <select id="bs${i}" onchange="onButtonChange()">${opts}</select>
        <button class="chevron" id="chev${i}" onclick="toggleExtras(${i})" title="Volume &amp; loop">▼</button>
      </div>
      ${missing ? `<div class="missing-warn">&#9888; "${cur}" not on SD card — select a replacement</div>` : ''}
      <div class="btn-extras" id="bex${i}">
        <span class="vol-label">Vol</span>
        <input type="range" class="vol-slider" id="bvol${i}" min="0" max="200" step="5" value="${gainPct}"
               oninput="document.getElementById('bvolv${i}').textContent=this.value+'%'; onButtonChange()"
               ondblclick="resetVol(${i})">
        <span class="vol-val" id="bvolv${i}">${gainPct}%</span>
        <label class="loop-label">
          <span class="toggle">
            <input type="checkbox" id="bloop${i}"${loop?' checked':''} onchange="onButtonChange()">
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

let btnSaveDebounce;
function onButtonChange() {
  clearTimeout(btnSaveDebounce);
  btnSaveDebounce = setTimeout(() => saveButtons(true), 400);
}

function resetVol(i) {
  document.getElementById('bvol'  + i).value = 100;
  document.getElementById('bvolv' + i).textContent = '100%';
  onButtonChange();
}

async function saveButtons(silent = false) {
  const payload = Array.from({length: btnConfig.length}, (_, i) => ({
    file: document.getElementById('bs'   + i)?.value   || '',
    gain: (parseInt(document.getElementById('bvol' + i)?.value  || 100)) / 100,
    loop: document.getElementById('bloop' + i)?.checked ?? true,
  }));
  const r = await fetch('/api/config/buttons', {
    method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify(payload)
  });
  if (r.ok) { btnConfig = payload; if (!silent) toast('Saved!', 'ok'); }
  else if (!silent) toast('Save failed', 'err');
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
    ? sdFiles.map(f => {
        const meta = [];
        if (f.ch   !== undefined) meta.push(f.ch === 1 ? 'mono' : `${f.ch}ch`);
        if (f.bits !== undefined) meta.push(`${f.bits}-bit`);
        if (f.sr   !== undefined) meta.push(`${(f.sr / 1000).toFixed(1)}kHz`);
        if (f.dur  !== undefined) meta.push(fmtDur(f.dur));
        const esc = f.name.replace(/'/g, "\\'");
        return `<div class="file-row" data-file="${f.name}">
          <div class="file-info">
            <span class="file-name">${f.name}</span>
            ${meta.length ? `<span class="file-meta">${meta.join(' · ')}</span>` : ''}
          </div>
          <span class="file-size">${fmtSize(f.size)}</span>
          <button class="btn btn-secondary" onclick="startRename('${esc}')" title="Rename">✎</button>
          <button class="btn btn-danger" onclick="deleteFile('${esc}')">Del</button>
        </div>`;
      }).join('')
    : '<div class="empty">No .wav files in /audio/ yet</div>';
}

function startRename(name) {
  const row = document.querySelector(`[data-file="${CSS.escape(name)}"]`);
  if (!row) return;
  const base = name.replace(/\.wav$/i, '');
  const esc  = name.replace(/'/g, "\\'");
  row.innerHTML = `
    <div class="file-info" style="flex:1;display:flex;align-items:center;gap:6px">
      <input id="renameInput" type="text" value="${base}"
             style="flex:1;background:#1e1e2e;color:#cdd6f4;border:1px solid #89b4fa;
                    border-radius:4px;padding:3px 7px;font-size:.9em"
             onkeydown="if(event.key==='Enter')confirmRename('${esc}');
                        if(event.key==='Escape')renderFiles()">
      <span style="color:#6c7086;font-size:.85em">.wav</span>
    </div>
    <button class="btn btn-primary"    style="padding:4px 10px" onclick="confirmRename('${esc}')">✓</button>
    <button class="btn btn-secondary"  style="padding:4px 10px" onclick="renderFiles()">✕</button>`;
  const inp = document.getElementById('renameInput');
  inp.focus(); inp.select();
}

async function confirmRename(oldName) {
  const inp = document.getElementById('renameInput');
  if (!inp) return;
  let newName = inp.value.trim();
  if (!newName) return;
  if (!newName.toLowerCase().endsWith('.wav')) newName += '.wav';
  if (newName === oldName) { renderFiles(); return; }
  const r = await fetch('/api/files/rename', {
    method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({old: oldName, new: newName})
  });
  const d = await r.json().catch(() => ({ok: false}));
  if (d.ok) { toast('Renamed to ' + d.new, 'ok'); loadFiles(); }
  else toast(d.msg || 'Rename failed', 'err');
}

function fmtSize(b) { return b>=1048576 ? (b/1048576).toFixed(1)+'M' : (b/1024).toFixed(0)+'K'; }
function fmtDur(s)  { const m=Math.floor(s/60),r=s%60; return m>0?`${m}m${r}s`:`${r}s`; }

async function deleteFile(name) {
  if (!confirm('Delete ' + name + '?')) return;
  await fetch('/api/files?name=' + encodeURIComponent(name), {method:'DELETE'});
  toast(name + ' deleted', 'ok');
  loadFiles();
}

// ── Audio conversion + upload ──────────────────────────────────────────────────

function getTargetRate(decodedRate) {
  const el = document.getElementById('targetRate');
  const v = el ? parseInt(el.value) : 48000;
  return v || decodedRate;   // 0 = "No resample" — use whatever the browser decoded to
}

function sanitizeName(name) {
  return name.replace(/\.[^.]+$/, '').replace(/[^a-zA-Z0-9_\-]/g, '_') + '.wav';
}

function writeStr(view, offset, str) {
  for (let i = 0; i < str.length; i++) view.setUint8(offset + i, str.charCodeAt(i));
}

function encodeWav(samples, rate) {
  const buf = new ArrayBuffer(44 + samples.byteLength);
  const v   = new DataView(buf);
  writeStr(v, 0,  'RIFF');
  v.setUint32( 4, 36 + samples.byteLength, true);
  writeStr(v, 8,  'WAVE');
  writeStr(v, 12, 'fmt ');
  v.setUint32(16, 16,     true);   // PCM
  v.setUint16(20,  1,     true);   // format = PCM
  v.setUint16(22,  1,     true);   // mono
  v.setUint32(24, rate,   true);
  v.setUint32(28, rate * 2, true); // byte rate (mono 16-bit)
  v.setUint16(32,  2,     true);   // block align
  v.setUint16(34, 16,     true);   // bits per sample
  writeStr(v, 36, 'data');
  v.setUint32(40, samples.byteLength, true);
  new Uint8Array(buf).set(new Uint8Array(samples.buffer), 44);
  return buf;
}

async function convertToWav(file) {
  const arrayBuf = await file.arrayBuffer();
  const ctx      = new AudioContext();
  const decoded  = await ctx.decodeAudioData(arrayBuf);
  await ctx.close();

  const rate     = getTargetRate(decoded.sampleRate);
  const frames   = Math.ceil(decoded.duration * rate);
  const offline  = new OfflineAudioContext(1, frames, rate);
  const src      = offline.createBufferSource();
  src.buffer     = decoded;
  src.connect(offline.destination);  // browser auto-downmixes stereo→mono
  src.start(0);
  const rendered = await offline.startRendering();

  const float32  = rendered.getChannelData(0);
  const int16    = new Int16Array(float32.length);
  for (let i = 0; i < float32.length; i++)
    int16[i] = Math.max(-32768, Math.min(32767, Math.round(float32[i] * 32767)));

  return encodeWav(int16, rate);
}

function uploadWavBuffer(wavBuf, name, onProgress) {
  return new Promise((resolve, reject) => {
    const blob = new Blob([wavBuf], {type: 'audio/wav'});
    const fd   = new FormData();
    fd.append('file', blob, name);
    const xhr  = new XMLHttpRequest();
    xhr.upload.onprogress = e => {
      if (e.lengthComputable && onProgress) onProgress(e.loaded / e.total);
    };
    xhr.onload  = () => resolve(xhr.status === 200);
    xhr.onerror = () => reject();
    xhr.open('POST', '/api/files/upload');
    xhr.send(fd);
  });
}

let _queueRunning = false;

async function queueFiles(fileList) {
  if (_queueRunning) { toast('Already processing — wait for current batch', 'err'); return; }
  const files = Array.from(fileList);
  if (!files.length) return;
  _queueRunning = true;

  const qDiv   = document.getElementById('convertQueue');
  const qList  = document.getElementById('queueList');
  const status = document.getElementById('uploadStatus');

  // Build per-file rows up front
  qDiv.style.display = 'block';
  status.textContent = '';
  qList.innerHTML = files.map((f, i) => {
    const out = sanitizeName(f.name);
    return `<div class="queue-row" id="qr${i}">
      <span class="queue-icon" id="qi${i}">&#9675;</span>
      <span class="queue-names"><span class="q-src">${f.name}</span><span class="q-arrow"> &#8594; </span><span class="q-dst">${out}</span></span>
      <span class="queue-step" id="qs${i}">waiting</span>
    </div>`;
  }).join('');

  let okCount = 0, failCount = 0;

  for (let i = 0; i < files.length; i++) {
    const file    = files[i];
    const outName = sanitizeName(file.name);
    const row  = document.getElementById(`qr${i}`);
    const icon = document.getElementById(`qi${i}`);
    const step = document.getElementById(`qs${i}`);

    row.className  = 'queue-row active';
    icon.innerHTML = '<span class="q-spin"></span>';
    step.textContent = 'converting';
    row.scrollIntoView({behavior: 'smooth', block: 'nearest'});

    try {
      const wav = await convertToWav(file);
      step.textContent = 'uploading';
      const ok = await uploadWavBuffer(wav, outName, pct => {
        step.textContent = `${Math.round(pct * 100)}%`;
      });
      if (ok) {
        row.className    = 'queue-row done';
        icon.textContent = '✓';
        step.textContent = fmtSize(wav.byteLength);
        okCount++;
      } else {
        row.className    = 'queue-row failed';
        icon.textContent = '✗';
        step.textContent = 'upload failed';
        failCount++;
      }
    } catch {
      row.className    = 'queue-row failed';
      icon.textContent = '✗';
      step.textContent = 'error';
      failCount++;
    }
  }

  const summary = `${okCount} uploaded${failCount ? `, ${failCount} failed` : ''}`;
  status.textContent = summary;
  toast(failCount ? `${summary}` : `✓ ${okCount} file${okCount !== 1 ? 's' : ''} uploaded`, failCount ? 'err' : 'ok');
  loadFiles();
  _queueRunning = false;
}

const dz = document.getElementById('dropZone');
dz.addEventListener('dragover', e => { e.preventDefault(); dz.classList.add('drag'); });
['dragleave','dragend'].forEach(ev => dz.addEventListener(ev, () => dz.classList.remove('drag')));
dz.addEventListener('drop', e => { e.preventDefault(); dz.classList.remove('drag'); queueFiles(e.dataTransfer.files); });

// ── Settings tab ──────────────────────────────────────────────────────────────

// Live settings: all updates debounced and sent immediately to MCU
let gainDebounce, fadeDebounce;

function onGainSlider(el) {
  document.getElementById('gainVal').textContent = Math.round(parseFloat(el.value) * 100) + '%';
  clearTimeout(gainDebounce);
  gainDebounce = setTimeout(() => onSettingChange(), 80);
}

function onTestGainSlider(el) {
  document.getElementById('testGainVal').textContent = parseFloat(el.value).toFixed(2);
  clearTimeout(gainDebounce);
  gainDebounce = setTimeout(() => onSettingChange(), 80);
}

function onSettingChange() {
  clearTimeout(fadeDebounce);
  fadeDebounce = setTimeout(() => {
    const obj = {
      masterGain: parseFloat(document.getElementById('masterGain').value),
      testGain: parseFloat(document.getElementById('testGain').value),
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
  // GET avoids bodyless-POST stall in AsyncWebServer
  await fetch(`/api/test/file?name=${encodeURIComponent(sel.value)}`);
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
      fetch(`/api/test/seek?pos=${targetPos}`);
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

// ── LED brightness ────────────────────────────────────────────────────────────
let ledBrightnessDebounce;
function onLedBrightness() {
  const val = parseFloat(document.getElementById('ledBrightness').value);
  document.getElementById('ledBrightnessVal').textContent = Math.round(val * 100) + '%';
  clearTimeout(ledBrightnessDebounce);
  ledBrightnessDebounce = setTimeout(() => {
    fetch('/api/settings', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({ledBrightness: val})
    });
  }, 80);
}

// ── LED test ──────────────────────────────────────────────────────────────────
async function testLed() {
  const n = document.getElementById('ledTestSelect')?.value ?? 0;
  await fetch(`/api/leds/test?n=${n}`);
}

// ── GPIO input monitor ────────────────────────────────────────────────────────

let inputPollTimer = null;

function startInputPolling() {
  stopInputPolling();
  pollInputs();
  inputPollTimer = setInterval(pollInputs, 200);
}

function stopInputPolling() {
  if (inputPollTimer) { clearInterval(inputPollTimer); inputPollTimer = null; }
}

async function pollInputs() {
  try {
    const d = await fetch('/api/inputs').then(r => r.json());
    const btns = d.buttons || [];
    for (let i = 0; i < 5; i++) {
      const el = document.getElementById('inp-btn-' + i);
      if (el) el.classList.toggle('active', !!btns[i]);
    }
    const hook = document.getElementById('inp-hook');
    if (hook) hook.classList.toggle('active', !!d.hook);
    const rst = document.getElementById('inp-reset');
    if (rst) rst.classList.toggle('active', !!d.reset);
  } catch {}
}

async function loadSettings() {
  try {
    const s = await fetch('/api/settings').then(r => r.json());
    const g = document.getElementById('masterGain');
    g.value = s.masterGain;
    document.getElementById('gainVal').textContent = Math.round(parseFloat(s.masterGain) * 100) + '%';
    if (s.testGain != null) {
      document.getElementById('testGain').value = s.testGain;
      document.getElementById('testGainVal').textContent = parseFloat(s.testGain).toFixed(2);
    }
    document.getElementById('startDelay').value = s.startDelay;
    const fi = document.getElementById('fadeInMs');
    fi.value = s.fadeInMs;
    document.getElementById('fadeInVal').textContent = s.fadeInMs + 'ms';
    const fo = document.getElementById('fadeOutMs');
    fo.value = s.fadeOutMs;
    document.getElementById('fadeOutVal').textContent = s.fadeOutMs + 'ms';
    if (s.ledBrightness != null) {
      document.getElementById('ledBrightness').value = s.ledBrightness;
      document.getElementById('ledBrightnessVal').textContent = Math.round(s.ledBrightness * 100) + '%';
    }
  } catch { toast('Could not load settings', 'err'); }
}

async function saveSettings() {
  const payload = {
    masterGain: parseFloat(document.getElementById('masterGain').value),
    testGain:   parseFloat(document.getElementById('testGain').value),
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
    document.getElementById('staLabel').textContent = d.connected ? d.sta_ssid : (d.ap_active ? 'Hotspot' : '');

    // AP mode banner
    const banner = document.getElementById('apBanner');
    if (banner) {
      banner.style.display = d.ap_active ? '' : 'none';
      const ssidEl = document.getElementById('apBannerSsid');
      if (ssidEl) ssidEl.textContent = d.ap_ssid || 'MillPhone-Setup';
    }

    document.getElementById('statusBlock').innerHTML = `
      <div class="info-pair"><span class="info-key">Hostname</span>
        <span><a href="http://themillphone.local" style="color:#e0e0e0">themillphone.local</a></span></div>
      <div class="info-pair"><span class="info-key">WiFi</span>
        <span>${d.connected ? '&#10003; ' + d.sta_ssid : '<span style="color:#f38ba8">Not connected</span>'}</span></div>
      ${d.connected ? `<div class="info-pair"><span class="info-key">Local IP</span><span>http://${d.sta_ip}</span></div>` : ''}
      ${d.ap_active ? `<div class="info-pair"><span class="info-key">Hotspot</span>
        <span>${d.ap_ssid} &mdash; http://${d.ap_ip}</span></div>` : ''}
    `;
  } catch {}
  try {
    const d = await fetch('/api/config').then(r => r.json());
    wifiList = d.wifi || [];
    renderWifiList();
  } catch {}
}

let scanResults = [];
let _scanInProgress = false;

async function _doScan(showSpinner) {
  if (_scanInProgress) return;
  _scanInProgress = true;
  const btn = document.getElementById('scanBtn');
  if (showSpinner && btn) { btn.textContent = 'Scanning…'; btn.style.pointerEvents = 'none'; }
  try {
    scanResults = await fetch('/api/wifi/scan').then(r => r.json());
    renderScanResults(scanResults);
    renderWifiList();    // update Connect buttons on saved networks
  } catch { if (showSpinner) toast('Scan failed', 'err'); }
  finally {
    _scanInProgress = false;
    if (btn) { btn.textContent = '↻ Scan'; btn.style.pointerEvents = ''; }
  }
}

function scanWifi() { _doScan(true); }

function renderScanResults(nets) {
  const el = document.getElementById('scanResults');
  if (!el) return;
  el.innerHTML = nets.length
    ? nets.map(n => `<div class="wifi-row">
        <span class="wifi-name">${n.ssid}
          ${n.active ? '<span style="color:#a6e3a1;font-size:.78em"> &#10003; connected</span>' : ''}
          <span style="color:#6c7086;font-size:.8em"> ${n.signal}% &middot; ${n.security}</span>
        </span>
        ${n.active ? '' : `<button class="btn btn-secondary" style="padding:3px 8px;font-size:.8em"
                onclick="fillSsid('${n.ssid.replace(/'/g,"\\'")}')">Use</button>`}
      </div>`).join('')
    : '<div class="empty" style="font-size:.85em">No networks found</div>';
}

function renderWifiList() {
  const el = document.getElementById('wifiList');
  if (!el) return;
  const bySSID = {};
  scanResults.forEach(n => { bySSID[n.ssid] = n; });
  el.innerHTML = wifiList.length
    ? wifiList.map(n => {
        const scan = bySSID[n.ssid];
        const inRange   = !!scan;
        const connected = scan && scan.active;
        return `<div class="wifi-row">
          <span class="wifi-name">${n.ssid}
            ${connected ? '<span style="color:#a6e3a1;font-size:.78em"> &#10003; connected</span>' : ''}
          </span>
          <div style="display:flex;gap:6px">
            ${inRange && !connected
              ? `<button class="btn btn-secondary" style="padding:4px 10px"
                         onclick="connectSaved('${n.name.replace(/'/g,"\\'")}','${n.ssid.replace(/'/g,"\\'")}')">Connect</button>`
              : ''}
            <button class="btn btn-danger" onclick="removeWifi('${n.name.replace(/'/g,"\\'")}')">Remove</button>
          </div>
        </div>`;
      }).join('')
    : '<div class="empty">No saved networks</div>';
}

async function connectSaved(name, ssid) {
  toast('Connecting to ' + ssid + '…');
  const r = await fetch('/api/wifi', {
    method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({action: 'connect', name})
  });
  const d = await r.json().catch(() => ({ok: false}));
  if (d.ok) {
    toast('Connected to ' + ssid, 'ok');
    setTimeout(loadStatus, 2000);
  } else toast(d.msg || 'Connection failed', 'err');
}

function fillSsid(ssid) {
  document.getElementById('newSsid').value = ssid;
  document.getElementById('newPass').focus();
}

async function addWifi() {
  const ssid = document.getElementById('newSsid').value.trim();
  const pass = document.getElementById('newPass').value;
  if (!ssid) { toast('Enter a network name', 'err'); return; }
  const r = await fetch('/api/wifi', {
    method:'POST', headers:{'Content-Type':'application/json'},
    body: JSON.stringify({action:'save', ssid, password: pass})
  });
  const d = await r.json().catch(() => ({ok: false, msg: 'error'}));
  if (d.ok) {
    document.getElementById('newSsid').value = '';
    document.getElementById('newPass').value = '';
    document.getElementById('scanResults').innerHTML = '';
    toast('Saved ' + ssid, 'ok');
    setTimeout(loadStatus, 1000);
  } else toast(d.msg || 'Failed', 'err');
}

async function removeWifi(name) {
  await fetch('/api/wifi', {method:'POST', headers:{'Content-Type':'application/json'},
    body: JSON.stringify({action:'remove', ssid: name})});
  toast(name + ' removed', 'ok');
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
    document.getElementById('gainVal').textContent = Math.round(parseFloat(sets.masterGain) * 100) + '%';
    document.getElementById('startDelay').value = sets.startDelay;
    document.getElementById('fadeInMs').value = sets.fadeInMs;
    document.getElementById('fadeInVal').textContent = sets.fadeInMs + 'ms';
    document.getElementById('fadeOutMs').value = sets.fadeOutMs;
    document.getElementById('fadeOutVal').textContent = sets.fadeOutMs + 'ms';
    if (sets.ledBrightness != null) {
      document.getElementById('ledBrightness').value = sets.ledBrightness;
      document.getElementById('ledBrightnessVal').textContent = Math.round(sets.ledBrightness * 100) + '%';
    }

    renderButtons();
    renderFiles();
    populateTestFiles(sdFiles);
  } catch { toast('Could not reach device', 'err'); }
  loadStatus();
}

loadAll();
setInterval(loadStatus, 15000);

// ── Console log panel (SSE) ───────────────────────────────────────────────────

let _logOpen = false, _logLines = 0, _logPaused = false;

function toggleLog() {
  _logOpen = !_logOpen;
  document.getElementById('logBodyWrap').classList.toggle('open', _logOpen);
  document.getElementById('logIcon').innerHTML = _logOpen ? '&#9660;' : '&#9658;';
  document.body.style.paddingBottom = _logOpen ? '200px' : '';
  if (_logOpen) {
    // scroll after the CSS transition finishes (~280ms)
    setTimeout(() => {
      const b = document.getElementById('logBody');
      if (!_logPaused) b.scrollTop = b.scrollHeight;
    }, 290);
  }
}

function pauseLog(e) {
  if (e) { e.preventDefault(); e.stopPropagation(); }
  _logPaused = !_logPaused;
  const btn = document.getElementById('logPause');
  btn.innerHTML  = _logPaused ? '&#9654;' : '&#9646;&#9646;';
  btn.title      = _logPaused ? 'Resume auto-scroll' : 'Pause auto-scroll';
  btn.classList.toggle('active', _logPaused);
}

function clearLog(e) {
  if (e) { e.preventDefault(); e.stopPropagation(); }
  document.getElementById('logBody').innerHTML = '';
  _logLines = 0;
  document.getElementById('logCount').textContent = '';
}

function appendLog(msg) {
  _logLines++;
  const el = document.getElementById('logBody');
  const line = document.createElement('div');
  line.className = 'log-line';
  line.textContent = msg.replace(/\n$/, '');
  el.appendChild(line);
  if (_logOpen && !_logPaused) el.scrollTop = el.scrollHeight;
  document.getElementById('logCount').textContent = '(' + _logLines + ')';
  while (el.childNodes.length > 500) el.removeChild(el.firstChild);
}

(function connectLogStream() {
  const es = new EventSource('/events');
  es.addEventListener('log', e => appendLog(e.data));
  es.onerror = () => setTimeout(connectLogStream, 3000);
})();

async function sendCmd() {
  const input = document.getElementById('logInput');
  const cmd   = input.value.trim();
  if (!cmd) return;
  appendLog('> ' + cmd);
  input.value = '';
  try {
    await fetch('/api/cmd', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({cmd})
    });
  } catch { appendLog('Error: could not reach device'); }
}

document.addEventListener('DOMContentLoaded', () => {
  const inp = document.getElementById('logInput');
  if (inp) inp.addEventListener('keydown', e => { if (e.key === 'Enter') sendCmd(); });
});
