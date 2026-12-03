(() => {
  const tabs = document.getElementById('studioTabs');
  const nowPlaying = document.getElementById('nowPlaying');
  const studioTitle = document.getElementById('studioTitle');
  const airNow = document.getElementById('airNow');
  const titles = {
    reporters: 'Reporteurs',
    playlist: 'Playlist',
    jingles: 'Jingles',
    stream: 'Diffusion',
  };

  let activeTab = 'reporters';
  let playlistState = null;
  let mediaSongs = [];
  let mediaJingles = [];
  let schedule = null;
  let statusTimer = 0;
  let progressTimer = 0;
  let passwordDirty = false;
  let lastStatus = null;
  /** @type {HTMLAudioElement | null} */
  let localAudio = null;
  let localMediaId = null;
  let localAdvanceBusy = false;
  /** Dernier media_id pour lequel on a déjà demandé un skip (anti double-avance). */
  let localAdvanceForId = null;

  function $(id) { return document.getElementById(id); }

  function notifyLocalAdvance() {
    const id = localMediaId;
    if (!id || localAdvanceBusy || localAdvanceForId === id) return;
    localAdvanceBusy = true;
    localAdvanceForId = id;
    // Empêche syncLocalMonitor de relancer le même fichier en échec.
    localMediaId = null;
    if (localAudio) {
      try { localAudio.pause(); } catch (_) {}
      localAudio.removeAttribute('src');
      try { localAudio.load(); } catch (_) {}
    }
    api('POST', '/radio/skip', {})
      .then(pollStatus)
      .catch(() => {})
      .finally(() => { localAdvanceBusy = false; });
  }

  function playLocalMonitor(audio) {
    const p = audio.play();
    if (!p || typeof p.then !== 'function') return;
    p.catch((err) => {
      const name = (err && err.name) || '';
      // Autoplay bloqué : ne pas avancer — l’utilisateur peut recliquer Lecture.
      if (name === 'NotAllowedError') return;
      notifyLocalAdvance();
    });
  }

  function ensureLocalAudio() {
    if (localAudio) return localAudio;
    localAudio = new Audio();
    localAudio.preload = 'auto';
    localAudio.addEventListener('ended', () => {
      notifyLocalAdvance();
    });
    // Fichier manquant / codec non supporté : pas d’« ended » → avancer.
    localAudio.addEventListener('error', () => {
      notifyLocalAdvance();
    });
    localAudio.addEventListener('timeupdate', () => {
      if (lastStatus && lastStatus.playing && !lastStatus.streaming) {
        paintProgress(lastStatus);
      }
    });
    return localAudio;
  }

  function syncLocalMonitor(st) {
    const audio = ensureLocalAudio();
    if (!st || !st.playing || st.streaming || st.paused) {
      if (localAudio && !localAudio.paused) {
        try { localAudio.pause(); } catch (_) {}
      }
      if (!st || !st.playing) {
        if (localAudio) {
          localAudio.removeAttribute('src');
          try { localAudio.load(); } catch (_) {}
        }
        localMediaId = null;
        localAdvanceForId = null;
      }
      return;
    }
    const cur = st.current;
    if (!cur || !cur.id) return;
    if (localAdvanceForId === cur.id) return;
    if (localMediaId === cur.id && localAudio && !localAudio.paused) return;
    if (localMediaId === cur.id && localAudio && localAudio.paused) {
      playLocalMonitor(localAudio);
      return;
    }
    localMediaId = cur.id;
    localAdvanceForId = null;
    audio.src = '/media/file/' + encodeURIComponent(cur.id);
    playLocalMonitor(audio);
  }

  function showMsg(el, msg) {
    if (!el) return;
    el.hidden = !msg;
    el.textContent = msg || '';
  }

  async function api(method, url, body) {
    const opts = { method, headers: { 'Content-Type': 'application/json' }, cache: 'no-store' };
    if (body !== undefined) opts.body = JSON.stringify(body);
    const res = await fetch(url, opts);
    const data = await res.json().catch(() => ({}));
    if (!res.ok && data && data.error) {
      const err = new Error(data.error);
      err.data = data;
      throw err;
    }
    return data;
  }

  function formatClock(sec) {
    const s = Math.max(0, Math.floor(Number(sec) || 0));
    const m = Math.floor(s / 60);
    const r = s % 60;
    return m + ':' + String(r).padStart(2, '0');
  }

  function paintProgress(st) {
    const fill = $('npProgress');
    const elapsedEl = $('npElapsed');
    const remainEl = $('npRemaining');
    const remainBig = $('npRemainingBig');
    if (!st || !st.playing) {
      if (fill) {
        fill.style.width = '0%';
        fill.className = 'antenna-progress-fill';
      }
      if (elapsedEl) elapsedEl.textContent = '0:00';
      if (remainEl) remainEl.textContent = '—';
      if (remainBig) remainBig.textContent = '—:—';
      return;
    }
    let elapsed = Number(st.elapsed_s) || 0;
    let duration = 0;
    if (localAudio && localMediaId && st.current && st.current.id === localMediaId) {
      if (Number.isFinite(localAudio.currentTime)) elapsed = localAudio.currentTime;
      if (Number.isFinite(localAudio.duration) && localAudio.duration > 0) {
        duration = localAudio.duration;
      }
    }
    if (st.current && st.current.duration_ms) {
      duration = Math.max(duration, Number(st.current.duration_ms) / 1000);
    }
    if (elapsedEl) elapsedEl.textContent = formatClock(elapsed);
    if (duration > 0) {
      const left = Math.max(0, duration - elapsed);
      if (remainEl) remainEl.textContent = '−' + formatClock(left);
      if (remainBig) remainBig.textContent = formatClock(left);
    } else {
      if (remainEl) remainEl.textContent = '—';
      if (remainBig) remainBig.textContent = formatClock(elapsed);
    }
    if (fill) {
      const pct = duration > 0 ? Math.min(100, (elapsed / duration) * 100) : 0;
      fill.style.width = pct + '%';
      fill.className = 'antenna-progress-fill';
      if (duration > 0) {
        const left = duration - elapsed;
        if (left <= 10) fill.classList.add('is-end-critical');
        else if (left <= 30) fill.classList.add('is-end-soon');
      }
    }
  }

  function switchTab(name) {
    activeTab = name;
    document.querySelectorAll('.tab').forEach((btn) => {
      btn.classList.toggle('is-active', btn.getAttribute('data-tab') === name);
    });
    ['reporters', 'playlist', 'jingles', 'stream'].forEach((id) => {
      const panel = $('panel-' + id);
      if (panel) panel.hidden = id !== name;
    });
    if (studioTitle) studioTitle.textContent = titles[name] || 'Radio';
    // Antenne toujours visible — console radio, pas onglet isolé
    if (nowPlaying) nowPlaying.hidden = false;
    if (name === 'playlist') refreshPlaylist().catch(() => {});
    if (name === 'jingles') refreshJingles().catch(() => {});
    if (name === 'stream') refreshStream().catch(() => {});
  }

  if (tabs) {
    tabs.addEventListener('click', (ev) => {
      const btn = ev.target.closest('[data-tab]');
      if (!btn) return;
      switchTab(btn.getAttribute('data-tab'));
    });
  }

  function renderNow(st) {
    lastStatus = st;
    const cur = st.current;
    const nxt = st.next;
    const curLabel = cur ? ((cur.kind === 'jingle' ? '[Jingle] ' : '') + cur.title) : '—';
    const nextLabel = nxt ? ((nxt.kind === 'jingle' ? '[Jingle] ' : '') + nxt.title) : '—';
    if ($('npCurrent')) $('npCurrent').textContent = curLabel;
    if ($('npNext')) $('npNext').textContent = nextLabel;
    if (nowPlaying) {
      nowPlaying.classList.toggle('is-live', !!(st.streaming || (st.playing && !st.paused)));
    }
    if ($('npStateLabel')) {
      // paused avant streaming : ne pas afficher « Diffusion live » si la sortie est coupée
      if (st.paused) $('npStateLabel').textContent = 'En pause';
      else if (st.streaming) $('npStateLabel').textContent = 'Diffusion live';
      else if (st.playing) $('npStateLabel').textContent = 'Lecture locale';
      else $('npStateLabel').textContent = 'À l’antenne';
    }
    if ($('npMode')) {
      $('npMode').textContent = st.play_mode ? ('Mode ' + st.play_mode) : '—';
    }
    if (airNow) {
      if (st.paused) {
        airNow.textContent = 'Pause · ' + (cur ? cur.title : '…');
        airNow.className = 'status-chip is-cache';
      } else if (st.streaming) {
        airNow.textContent = 'ON AIR · ' + (cur ? cur.title : '…');
        airNow.className = 'status-chip is-air';
      } else if (st.playing) {
        airNow.textContent = 'Local · ' + (cur ? cur.title : '…');
        airNow.className = 'status-chip is-live';
      } else {
        airNow.textContent = 'Antenne arrêtée';
        airNow.className = 'status-chip';
      }
    }
    const bits = [];
    if (st.streaming && !st.paused) bits.push('Icecast/Shoutcast ON');
    if (st.ffmpeg_found === false) bits.push('ffmpeg manquant');
    if (st.error) bits.push(st.error);
    if ($('npMeta')) $('npMeta').textContent = bits.join(' · ');
    if ($('stStatus')) {
      const liveOn = !!(st.streaming && !st.paused);
      $('stStatus').className = 'stream-status' + (liveOn ? ' is-on' : '');
      if (st.paused) {
        $('stStatus').textContent = st.streaming
          ? ('En pause (diffusion coupée)' + (cur ? ' — ' + cur.title : ''))
          : ('Pause (locale)' + (cur ? ' — ' + cur.title : ''));
      } else if (st.streaming) {
        $('stStatus').textContent = 'Diffusion active' + (cur ? ' — ' + cur.title : '');
      } else if (st.playing) {
        $('stStatus').textContent = 'Lecture locale';
      } else {
        $('stStatus').textContent = 'Arrêté';
      }
    }
    if ($('btnRadioPlay')) {
      $('btnRadioPlay').textContent = st.paused ? 'Reprendre' : 'Lecture';
    }
    if ($('btnRadioPause')) {
      $('btnRadioPause').disabled = !!st.streaming;
      $('btnRadioPause').title = st.streaming
        ? 'Indisponible pendant la diffusion live — utilisez Arrêter'
        : 'Pause';
    }
    paintProgress(st);
    syncLocalMonitor(st);
    markPlayingInQueue(cur && cur.id);
  }

  function markPlayingInQueue(mediaId) {
    document.querySelectorAll('#playlistItems .media-row').forEach((row) => {
      row.classList.toggle('is-playing', !!(mediaId && row.getAttribute('data-id') === mediaId));
    });
  }

  async function pollStatus() {
    try {
      const st = await api('GET', '/radio/status');
      renderNow(st);
    } catch (_) {}
  }

  function startStatusPoll() {
    clearInterval(statusTimer);
    clearInterval(progressTimer);
    statusTimer = setInterval(pollStatus, 1500);
    progressTimer = setInterval(() => {
      if (lastStatus) paintProgress(lastStatus);
    }, 500);
    pollStatus();
  }

  // —— Playlist ——
  async function refreshPlaylist() {
    const [pl, media] = await Promise.all([
      api('GET', '/playlists'),
      api('GET', '/media?kind=song'),
    ]);
    playlistState = pl.active || (pl.playlists && pl.playlists[0]);
    mediaSongs = media.items || [];
    if ($('playMode') && playlistState) $('playMode').value = playlistState.play_mode || 'sequential';
    if ($('plLoop') && playlistState) $('plLoop').checked = !!playlistState.loop;
    renderPlaylistItems();
  }

  function updatePlaylistCount() {
    const countEl = $('plCount');
    const items = (playlistState && playlistState.items) || [];
    if (countEl) countEl.textContent = String(items.length);
    const empty = $('plEmpty');
    if (empty) empty.hidden = items.length > 0 || mediaSongs.length > 0;
    return items.length;
  }

  function buildQueueRow(it, idx, itemsLen, byId) {
    const m = byId[it.media_id];
    const li = document.createElement('li');
    li.className = 'media-row' + (idx === 0 ? ' is-head' : '');
    li.setAttribute('data-id', it.media_id);
    li.setAttribute('data-playable', '1');
    li.title = 'Double-clic : lire maintenant';
    const title = document.createElement('span');
    title.className = 'media-title';
    title.innerHTML = '<span class="media-idx">' + (idx + 1) + '.</span>'
      + escapeHtml((m && m.title) || it.media_id)
      + (idx === 0 ? ' <em class="meta">tête de file</em>' : '');
    li.appendChild(title);
    const actions = document.createElement('div');
    actions.className = 'row-actions';
    const up = document.createElement('button');
    up.type = 'button';
    up.className = 'btn ghost btn-compact';
    up.textContent = '↑';
    up.disabled = idx === 0;
    up.onclick = (ev) => { ev.stopPropagation(); moveItem(idx, -1); };
    const down = document.createElement('button');
    down.type = 'button';
    down.className = 'btn ghost btn-compact';
    down.textContent = '↓';
    down.disabled = idx === itemsLen - 1;
    down.onclick = (ev) => { ev.stopPropagation(); moveItem(idx, 1); };
    const rm = document.createElement('button');
    rm.type = 'button';
    rm.className = 'btn ghost btn-compact';
    rm.textContent = 'Retirer';
    rm.onclick = (ev) => {
      ev.stopPropagation();
      playlistState.items = ((playlistState && playlistState.items) || []).filter((_, i) => i !== idx);
      renderPlaylistItems();
    };
    actions.appendChild(up);
    actions.appendChild(down);
    actions.appendChild(rm);
    li.appendChild(actions);
    li.addEventListener('dblclick', (ev) => {
      if (ev.target.closest('button')) return;
      playNowAt(idx).catch((e) => showMsg($('plErr'), e.message || 'Lecture impossible'));
    });
    return li;
  }

  /** File progressive : liste ordonnée stable qui s’allonge — pas de remplacement volatil. */
  function renderPlaylistItems() {
    const ul = $('playlistItems');
    const lib = $('playlistLib');
    if (!ul) return;
    const items = (playlistState && playlistState.items) || [];
    const byId = Object.fromEntries(mediaSongs.map((m) => [m.id, m]));
    updatePlaylistCount();

    const existing = Array.from(ul.querySelectorAll(':scope > .media-row'));
    const existingIds = existing.map((row) => row.getAttribute('data-id') || '');
    const nextIds = items.map((it) => it.media_id);
    // Croissance pure en queue : append les nouveaux sans tout détruire (anti-flicker).
    const isPureAppend = nextIds.length >= existingIds.length
      && existingIds.every((id, i) => id === nextIds[i]);

    if (isPureAppend && existingIds.length > 0) {
      for (let idx = existingIds.length; idx < items.length; idx += 1) {
        ul.appendChild(buildQueueRow(items[idx], idx, items.length, byId));
      }
      // Recalcul ↑/↓ disabled + tête de file sur la dernière tranche
      Array.from(ul.querySelectorAll(':scope > .media-row')).forEach((row, idx) => {
        row.classList.toggle('is-head', idx === 0);
        const idxEl = row.querySelector('.media-idx');
        if (idxEl) idxEl.textContent = (idx + 1) + '.';
        const meta = row.querySelector('em.meta');
        if (idx === 0 && !meta) {
          const title = row.querySelector('.media-title');
          if (title) {
            const em = document.createElement('em');
            em.className = 'meta';
            em.textContent = 'tête de file';
            title.appendChild(document.createTextNode(' '));
            title.appendChild(em);
          }
        } else if (idx !== 0 && meta) {
          meta.remove();
        }
        const buttons = row.querySelectorAll('button');
        if (buttons[0]) buttons[0].disabled = idx === 0;
        if (buttons[1]) buttons[1].disabled = idx === items.length - 1;
      });
    } else {
      ul.innerHTML = '';
      items.forEach((it, idx) => {
        ul.appendChild(buildQueueRow(it, idx, items.length, byId));
      });
    }

    if (lib) lib.innerHTML = '';
    const inPl = new Set(items.map((x) => x.media_id));
    const libTarget = lib || ul;
    mediaSongs.forEach((m) => {
      if (inPl.has(m.id)) return;
      const li = document.createElement('li');
      li.className = 'media-row is-lib';
      li.innerHTML = '<span class="media-title">' + escapeHtml(m.title) + '</span>';
      const actions = document.createElement('div');
      actions.className = 'row-actions';
      const add = document.createElement('button');
      add.type = 'button';
      add.className = 'btn ghost btn-compact';
      add.textContent = 'Ajouter à la file';
      add.onclick = () => {
        playlistState.items = (playlistState.items || []).concat([{ media_id: m.id, order: (playlistState.items || []).length }]);
        renderPlaylistItems();
      };
      const del = document.createElement('button');
      del.type = 'button';
      del.className = 'btn ghost btn-compact';
      del.textContent = 'Supprimer';
      del.onclick = async () => {
        await api('POST', '/media/delete', { id: m.id });
        await refreshPlaylist();
      };
      actions.appendChild(add);
      actions.appendChild(del);
      li.appendChild(actions);
      libTarget.appendChild(li);
    });

    if (lastStatus && lastStatus.current) markPlayingInQueue(lastStatus.current.id);
  }

  function moveItem(idx, delta) {
    const items = (playlistState.items || []).slice();
    const j = idx + delta;
    if (j < 0 || j >= items.length) return;
    const t = items[idx];
    items[idx] = items[j];
    items[j] = t;
    playlistState.items = items;
    renderPlaylistItems();
  }

  async function playNowAt(idx) {
    showMsg($('plErr'), '');
    const items = (playlistState.items || []).slice();
    if (idx < 0 || idx >= items.length) return;
    const mediaId = items[idx].media_id;
    // File progressive : ordre stable — lecture immédiate sans remonter / réordonner.
    const st = await api('POST', '/radio/play-now', { id: mediaId });
    if (st.error) throw new Error(st.error);
    markPlayingInQueue(mediaId);
    renderNow(st);
  }

  function escapeHtml(s) {
    return String(s || '').replace(/[&<>"']/g, (c) => ({
      '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
    }[c]));
  }

  function hasNativePicker() {
    return !!(window.pywebview && window.pywebview.api
      && typeof window.pywebview.api.pick_audio_files === 'function');
  }

  function hasNativeManyPicker() {
    return !!(window.pywebview && window.pywebview.api
      && typeof window.pywebview.api.pick_many_audio_files === 'function');
  }

  function setImportStatus(msg, which) {
    const el = $(which === 'jingle' ? 'jgImportStatus' : 'plImportStatus');
    if (!el) return;
    el.hidden = !msg;
    el.textContent = msg || '';
  }

  function summarizeImport(result, okLabel, totalInQueue) {
    const imported = (result && result.imported) || [];
    const errors = (result && result.errors) || [];
    let msg = imported.length ? (imported.length + ' ' + okLabel) : 'Aucun fichier importé';
    if (typeof totalInQueue === 'number' && totalInQueue >= 0) {
      msg += ' — file : ' + totalInQueue + ' titre(s)';
    }
    if (errors.length) {
      const skipped = errors.filter((e) => /40\s*Mo|trop volumineux/i.test(String(e.error || '')));
      const other = errors.length - skipped.length;
      if (skipped.length) msg += ' · ' + skipped.length + ' ignoré(s) (>40 Mo)';
      if (other > 0) msg += ' · ' + other + ' erreur(s)';
      if (skipped.length && skipped[0].path) {
        msg += ' — ex. ' + skipped[0].path;
      } else if (errors[0] && errors[0].error) {
        msg += ' — ' + errors[0].error;
      }
    }
    return { imported, errors, msg };
  }

  function fileToBase64(file) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => {
        const s = String(reader.result || '');
        const i = s.indexOf(',');
        resolve(i >= 0 ? s.slice(i + 1) : s);
      };
      reader.onerror = () => reject(reader.error || new Error('Lecture fichier impossible'));
      reader.readAsDataURL(file);
    });
  }

  async function appendImportedToPlaylist(imported) {
    if (!imported || !imported.length) return;
    playlistState = playlistState || { id: 'pl_default', items: [] };
    const base = (playlistState.items || []).length;
    const add = imported.map((it, i) => ({ media_id: it.id, order: base + i }));
    playlistState.items = (playlistState.items || []).concat(add);
    // Médias locaux pour titres immédiats (file progressive avant refresh complet).
    imported.forEach((it) => {
      if (!it || !it.id) return;
      if (!mediaSongs.some((m) => m.id === it.id)) mediaSongs = mediaSongs.concat([it]);
    });
    await api('POST', '/playlists/update', {
      id: playlistState.id,
      items: playlistState.items,
      play_mode: $('playMode').value,
      loop: $('plLoop').checked,
    });
    renderPlaylistItems();
  }

  function normalizePickedPaths(raw) {
    if (!raw) return [];
    if (typeof raw === 'string') {
      const s = raw.trim();
      return s ? [s] : [];
    }
    if (!Array.isArray(raw)) return [];
    return raw.map((p) => String(p || '').trim()).filter(Boolean);
  }

  async function importDiskPaths(paths, kind, opts) {
    const cleaned = normalizePickedPaths(paths);
    if (!cleaned.length) return { count: 0, imported: [], errors: [] };
    const progressive = !!(opts && opts.progressive);
    const statusKind = kind === 'jingle' ? 'jingle' : 'song';
    if (!progressive || cleaned.length === 1) {
      return api('POST', '/media/import-batch', { paths: cleaned, kind });
    }
    // Import progressif : un fichier après l’autre, la file s’allonge à chaque pas.
    const imported = [];
    const errors = [];
    for (let i = 0; i < cleaned.length; i += 1) {
      setImportStatus('Import ' + (i + 1) + ' / ' + cleaned.length + '…', statusKind);
      try {
        const part = await api('POST', '/media/import-batch', { paths: [cleaned[i]], kind });
        const batch = (part && part.imported) || [];
        const errs = (part && part.errors) || [];
        imported.push(...batch);
        errors.push(...errs);
        if (kind !== 'jingle' && batch.length) {
          await appendImportedToPlaylist(batch);
          updatePlaylistCount();
        } else if (kind === 'jingle' && batch.length && typeof opts.onJingleProgress === 'function') {
          await opts.onJingleProgress(batch, imported, i, cleaned.length);
        }
      } catch (e) {
        errors.push({ path: cleaned[i], error: (e && e.message) || String(e) });
      }
    }
    return { ok: true, imported, errors, count: imported.length, progressive: true };
  }

  async function importBrowserFiles(fileList, kind) {
    const files = Array.from(fileList || []).filter((f) => f && f.name);
    if (!files.length) return { count: 0, imported: [], errors: [] };
    // Chemins absolus parfois exposés (WebView2) — préférer l’API disque
    const absPaths = files
      .map((f) => (typeof f.path === 'string' ? f.path : ''))
      .filter((p) => p && (p.includes('\\') || p.startsWith('/')));
    if (absPaths.length === files.length && absPaths.length > 0) {
      return importDiskPaths(absPaths, kind, {
        progressive: kind !== 'jingle' && absPaths.length > 1,
      });
    }
    const statusKind = kind === 'jingle' ? 'jingle' : 'song';
    // Upload progressif fichier par fichier pour allonger la file progressivement
    if (kind !== 'jingle' && files.length > 1) {
      const imported = [];
      const errors = [];
      for (let i = 0; i < files.length; i += 1) {
        const f = files[i];
        setImportStatus('Import ' + (i + 1) + ' / ' + files.length + '…', statusKind);
        if (f.size > 40 * 1024 * 1024) {
          errors.push({
            path: f.name,
            error: 'Fichier trop volumineux (>40 Mo) pour l’import navigateur — utilisez Plusieurs… (dialogue Windows)',
          });
          continue;
        }
        try {
          const data_base64 = await fileToBase64(f);
          const part = await api('POST', '/media/upload', {
            kind,
            files: [{ filename: f.name, data_base64 }],
          });
          const batch = (part && part.imported) || [];
          imported.push(...batch);
          errors.push(...((part && part.errors) || []));
          if (batch.length) {
            await appendImportedToPlaylist(batch);
            updatePlaylistCount();
          }
        } catch (e) {
          errors.push({ path: f.name, error: (e && e.message) || String(e) });
        }
      }
      return { ok: true, imported, errors, count: imported.length, progressive: true };
    }
    setImportStatus('Envoi de ' + files.length + ' fichier(s)…', statusKind);
    const payload = [];
    const skipped = [];
    for (const f of files) {
      // Limite pratique : ~40 Mo / fichier côté JSON
      if (f.size > 40 * 1024 * 1024) {
        skipped.push({
          path: f.name,
          error: 'Fichier trop volumineux (>40 Mo) pour l’import navigateur — utilisez Ajouter… (dialogue Windows) ou un chemin disque',
        });
        continue;
      }
      const data_base64 = await fileToBase64(f);
      payload.push({ filename: f.name, data_base64 });
    }
    if (!payload.length) {
      return { ok: true, imported: [], errors: skipped, count: 0 };
    }
    const result = await api('POST', '/media/upload', { kind, files: payload });
    result.errors = (result.errors || []).concat(skipped);
    return result;
  }

  async function finishSongImport(result, opts) {
    const alreadyAppended = !!(result && result.progressive) || !!(opts && opts.alreadyAppended);
    const imported = (result && result.imported) || [];
    if (!alreadyAppended) {
      await appendImportedToPlaylist(imported);
    }
    // Resync léger biblio / états sans flash si déjà progressif
    try {
      const media = await api('GET', '/media?kind=song');
      mediaSongs = media.items || [];
      renderPlaylistItems();
    } catch (_) {
      await refreshPlaylist();
    }
    const total = updatePlaylistCount();
    const { errors, msg } = summarizeImport(result, 'titre(s) ajouté(s) à la file', total);
    setImportStatus(msg, 'song');
    if (!imported.length && errors.length) {
      showMsg($('plErr'), errors[0].error || 'Import impossible');
    } else {
      showMsg($('plErr'), '');
    }
  }

  async function finishJingleImport(result) {
    const imported = (result && result.imported) || [];
    const { errors, msg } = summarizeImport(result, 'jingle(s) ajouté(s) à la cartouche', undefined);
    schedule = schedule || {};
    const bt = schedule.between_tracks || { jingle_ids: [] };
    bt.jingle_ids = (bt.jingle_ids || []).concat(imported.map((it) => it.id));
    schedule.between_tracks = bt;
    // Pads cartouche : les nouveaux jingles sont aussi en favoris
    const favs = new Set(schedule.favorites || []);
    imported.forEach((it) => favs.add(it.id));
    schedule.favorites = [...favs];
    await api('POST', '/jingles/schedule', { schedule });
    await refreshJingles();
    setImportStatus(msg, 'jingle');
    const errEl = $('jgImportErr') || $('jgErr');
    if (!imported.length && errors.length) {
      showMsg(errEl, errors[0].error || 'Import impossible');
    } else {
      showMsg(errEl, '');
      showMsg($('jgErr'), '');
    }
  }

  async function pickAndImportSongs(mode) {
    // mode: 'one' | 'many' | 'folder'
    showMsg($('plErr'), '');
    setImportStatus('');
    try {
      if (hasNativePicker()) {
        if (mode === 'folder') {
          const picked = await window.pywebview.api.pick_audio_folder();
          if (!picked || !picked.ok) throw new Error((picked && picked.error) || 'Sélection annulée');
          const folder = picked.folder || (picked.paths && picked.paths[0]) || '';
          if (!folder) return;
          setImportStatus('Import du dossier…');
          // Dossier : lister puis import progressif chemin par chemin
          const listed = await api('POST', '/media/import-folder', {
            folder, kind: 'song', recursive: true, list_only: true,
          }).catch(() => null);
          if (listed && Array.isArray(listed.paths) && listed.paths.length) {
            const result = await importDiskPaths(listed.paths, 'song', { progressive: true });
            await finishSongImport(result, { alreadyAppended: true });
            return;
          }
          const result = await api('POST', '/media/import-folder', { folder, kind: 'song', recursive: true });
          await finishSongImport(result);
          return;
        }
        let picked;
        if (mode === 'many' && hasNativeManyPicker()) {
          picked = await window.pywebview.api.pick_many_audio_files();
        } else {
          picked = await window.pywebview.api.pick_audio_files(mode === 'many' ? true : false);
        }
        if (!picked || !picked.ok) throw new Error((picked && picked.error) || 'Sélection annulée');
        const paths = normalizePickedPaths(picked.paths);
        if (!paths.length) return;
        setImportStatus(mode === 'many' ? ('Import de ' + paths.length + ' fichier(s)…') : 'Import…');
        const result = await importDiskPaths(paths, 'song', { progressive: mode === 'many' && paths.length > 1 });
        await finishSongImport(result, { alreadyAppended: !!(result && result.progressive) });
        return;
      }
      // Fallback navigateur
      const input = $(mode === 'folder' ? 'fileSongFolder' : (mode === 'many' ? 'fileSongMany' : 'fileSongOne'));
      if (!input) throw new Error('Sélecteur fichier indisponible');
      input.value = '';
      input.onchange = async () => {
        try {
          if (!input.files || !input.files.length) return;
          setImportStatus('Import de ' + input.files.length + ' fichier(s)…');
          const result = await importBrowserFiles(input.files, 'song');
          await finishSongImport(result);
        } catch (e) {
          showMsg($('plErr'), e.message || 'Import impossible');
        } finally {
          input.onchange = null;
        }
      };
      input.click();
    } catch (e) {
      showMsg($('plErr'), e.message || 'Import impossible');
    }
  }

  async function pickAndImportJingles(mode) {
    showMsg($('jgErr'), '');
    showMsg($('jgImportErr'), '');
    setImportStatus('', 'jingle');
    try {
      if (hasNativePicker()) {
        if (mode === 'folder') {
          const picked = await window.pywebview.api.pick_audio_folder();
          if (!picked || !picked.ok) throw new Error((picked && picked.error) || 'Sélection annulée');
          const folder = picked.folder || (picked.paths && picked.paths[0]) || '';
          if (!folder) return;
          setImportStatus('Import du dossier…', 'jingle');
          const result = await api('POST', '/media/import-folder', { folder, kind: 'jingle', recursive: true });
          await finishJingleImport(result);
          return;
        }
        let picked;
        if (mode === 'many' && hasNativeManyPicker()) {
          picked = await window.pywebview.api.pick_many_audio_files();
        } else {
          picked = await window.pywebview.api.pick_audio_files(mode === 'many' ? true : false);
        }
        if (!picked || !picked.ok) throw new Error((picked && picked.error) || 'Sélection annulée');
        const paths = normalizePickedPaths(picked.paths);
        if (!paths.length) return;
        setImportStatus('Import…', 'jingle');
        const result = await importDiskPaths(paths, 'jingle');
        await finishJingleImport(result);
        return;
      }
      const input = $(mode === 'folder' ? 'fileJingleFolder' : (mode === 'many' ? 'fileJingleMany' : 'fileJingleOne'));
      if (!input) throw new Error('Sélecteur fichier indisponible');
      input.value = '';
      input.onchange = async () => {
        try {
          if (!input.files || !input.files.length) return;
          setImportStatus('Import…', 'jingle');
          const result = await importBrowserFiles(input.files, 'jingle');
          await finishJingleImport(result);
        } catch (e) {
          showMsg($('jgImportErr') || $('jgErr'), e.message || 'Import impossible');
        } finally {
          input.onchange = null;
        }
      };
      input.click();
    } catch (e) {
      showMsg($('jgImportErr') || $('jgErr'), e.message || 'Import impossible');
    }
  }

  $('btnAddSong') && $('btnAddSong').addEventListener('click', () => pickAndImportSongs('one'));
  $('btnAddSongs') && $('btnAddSongs').addEventListener('click', () => pickAndImportSongs('many'));
  $('btnAddSongFolder') && $('btnAddSongFolder').addEventListener('click', () => pickAndImportSongs('folder'));
  $('btnAddJingle') && $('btnAddJingle').addEventListener('click', () => pickAndImportJingles('one'));
  $('btnAddJingles') && $('btnAddJingles').addEventListener('click', () => pickAndImportJingles('many'));
  $('btnAddJingleFolder') && $('btnAddJingleFolder').addEventListener('click', () => pickAndImportJingles('folder'));

  function wireDropPanel(panelId, kind) {
    const panel = $(panelId);
    if (!panel) return;
    ['dragenter', 'dragover'].forEach((evName) => {
      panel.addEventListener(evName, (ev) => {
        ev.preventDefault();
        panel.classList.add('is-drop-target');
      });
    });
    panel.addEventListener('dragleave', (ev) => {
      if (ev.target !== panel) return;
      panel.classList.remove('is-drop-target');
    });
    panel.addEventListener('drop', async (ev) => {
      ev.preventDefault();
      panel.classList.remove('is-drop-target');
      try {
        const files = ev.dataTransfer && ev.dataTransfer.files;
        if (!files || !files.length) return;
        setImportStatus('Import…', kind === 'jingle' ? 'jingle' : 'song');
        const result = await importBrowserFiles(files, kind);
        if (kind === 'jingle') await finishJingleImport(result);
        else await finishSongImport(result, { alreadyAppended: !!(result && result.progressive) });
      } catch (e) {
        showMsg($(kind === 'jingle' ? 'jgImportErr' : 'plErr') || $('jgErr'), e.message || 'Import impossible');
      }
    });
  }
  wireDropPanel('panel-playlist', 'song');
  wireDropPanel('panel-jingles', 'jingle');

  $('btnImportSong') && $('btnImportSong').addEventListener('click', async () => {
    showMsg($('plErr'), '');
    try {
      const path = ($('importSongPath').value || '').trim();
      if (!path) throw new Error('Indiquez le chemin du fichier');
      const result = await importDiskPaths([path], 'song');
      await finishSongImport(result);
      $('importSongPath').value = '';
    } catch (e) {
      showMsg($('plErr'), e.message || 'Import impossible');
    }
  });

  $('btnSavePlaylist') && $('btnSavePlaylist').addEventListener('click', async () => {
    showMsg($('plErr'), '');
    try {
      await api('POST', '/playlists/update', {
        id: playlistState.id,
        items: playlistState.items || [],
        play_mode: $('playMode').value,
        loop: $('plLoop').checked,
      });
      await refreshPlaylist();
    } catch (e) {
      showMsg($('plErr'), e.message || 'Enregistrement impossible');
    }
  });

  $('playMode') && $('playMode').addEventListener('change', async () => {
    try {
      await api('POST', '/playlists/mode', {
        id: playlistState && playlistState.id,
        play_mode: $('playMode').value,
      });
      pollStatus();
    } catch (e) {
      showMsg($('plErr'), e.message);
    }
  });

  // —— Jingles ——
  async function refreshJingles() {
    const [media, sched] = await Promise.all([
      api('GET', '/media?kind=jingle'),
      api('GET', '/jingles/schedule'),
    ]);
    mediaJingles = media.items || [];
    schedule = sched.schedule || {};
    const bt = schedule.between_tracks || {};
    if ($('btEnabled')) $('btEnabled').checked = !!bt.enabled;
    if ($('btEvery')) $('btEvery').value = String(bt.every_n_songs || 3);
    if ($('btPick')) $('btPick').value = bt.pick || 'random';
    renderJingleLists();
  }

  function renderJingleLists() {
    const cart = $('jingleCart');
    const cartEmpty = $('cartEmpty');
    const list = $('jingleList');
    const clockUl = $('clockList');
    if (cart) cart.innerHTML = '';
    if (list) list.innerHTML = '';
    if (clockUl) clockUl.innerHTML = '';
    const pool = new Set(((schedule.between_tracks || {}).jingle_ids) || []);
    const favIds = (schedule.favorites || []).filter(Boolean);
    const favSet = new Set(favIds);
    // Cartouche : favoris s’ils existent, sinon tous les jingles (pads fire).
    const cartItems = favIds.length
      ? mediaJingles.filter((m) => favSet.has(m.id))
      : mediaJingles.slice();
    if (cartEmpty) cartEmpty.hidden = true;

    if (cart && !cartItems.length) {
      for (let i = 0; i < 8; i += 1) {
        const b = document.createElement('button');
        b.type = 'button';
        b.className = 'btn ghost btn-compact cart-btn is-empty';
        b.textContent = 'Vide';
        b.disabled = true;
        cart.appendChild(b);
      }
    }

    cartItems.forEach((m) => {
      if (!cart) return;
      const b = document.createElement('button');
      b.type = 'button';
      b.className = 'btn ghost btn-compact cart-btn' + (favSet.has(m.id) ? ' is-fav' : '');
      b.textContent = m.title;
      b.title = 'Jouer maintenant';
      b.onclick = () => api('POST', '/jingles/fire', { id: m.id }).then(pollStatus).catch((e) => showMsg($('jgErr'), e.message));
      cart.appendChild(b);
    });

    mediaJingles.forEach((m) => {
      if (!list) return;
      const li = document.createElement('li');
      li.className = 'media-row';
      const inPool = pool.has(m.id);
      const isFav = favSet.has(m.id);
      li.innerHTML = '<span class="media-title">' + escapeHtml(m.title)
        + (inPool ? ' <em class="meta">· pool</em>' : '')
        + (isFav ? ' <em class="meta">· cartouche</em>' : '')
        + '</span>';
      const actions = document.createElement('div');
      actions.className = 'row-actions';
      const toggle = document.createElement('button');
      toggle.type = 'button';
      toggle.className = 'btn ghost btn-compact';
      toggle.textContent = inPool ? 'Retirer du pool' : 'Ajouter au pool';
      toggle.onclick = () => {
        const bt = schedule.between_tracks || { jingle_ids: [] };
        const ids = new Set(bt.jingle_ids || []);
        if (ids.has(m.id)) ids.delete(m.id); else ids.add(m.id);
        bt.jingle_ids = [...ids];
        schedule.between_tracks = bt;
        renderJingleLists();
      };
      const favBtn = document.createElement('button');
      favBtn.type = 'button';
      favBtn.className = 'btn ghost btn-compact';
      favBtn.textContent = isFav ? 'Ôter cartouche' : 'Cartouche';
      favBtn.onclick = () => {
        const favs = new Set(schedule.favorites || []);
        if (favs.has(m.id)) favs.delete(m.id); else favs.add(m.id);
        schedule.favorites = [...favs];
        renderJingleLists();
      };
      const del = document.createElement('button');
      del.type = 'button';
      del.className = 'btn ghost btn-compact';
      del.textContent = 'Supprimer';
      del.onclick = async () => {
        await api('POST', '/media/delete', { id: m.id });
        await refreshJingles();
      };
      actions.appendChild(toggle);
      actions.appendChild(favBtn);
      actions.appendChild(del);
      li.appendChild(actions);
      list.appendChild(li);
    });

    (schedule.clock || []).forEach((entry, idx) => {
      if (!clockUl) return;
      const li = document.createElement('li');
      li.className = 'media-row';
      li.innerHTML = '<span class="media-title">Horaire ' + escapeHtml(entry.time)
        + ' · ' + escapeHtml(entry.pick || 'sequential')
        + ' · ' + ((entry.jingle_ids || []).length) + ' jingle(s)</span>';
      const rm = document.createElement('button');
      rm.type = 'button';
      rm.className = 'btn ghost btn-compact';
      rm.textContent = 'Retirer';
      rm.onclick = () => {
        schedule.clock = (schedule.clock || []).filter((_, i) => i !== idx);
        renderJingleLists();
      };
      const actions = document.createElement('div');
      actions.className = 'row-actions';
      actions.appendChild(rm);
      li.appendChild(actions);
      clockUl.appendChild(li);
    });
  }

  $('btnImportJingle') && $('btnImportJingle').addEventListener('click', async () => {
    showMsg($('jgErr'), '');
    showMsg($('jgImportErr'), '');
    try {
      const path = ($('importJinglePath').value || '').trim();
      if (!path) throw new Error('Indiquez le chemin du fichier');
      const result = await importDiskPaths([path], 'jingle');
      await finishJingleImport(result);
      $('importJinglePath').value = '';
    } catch (e) {
      showMsg($('jgImportErr') || $('jgErr'), e.message || 'Import impossible');
    }
  });

  $('btnAddClock') && $('btnAddClock').addEventListener('click', () => {
    const t = ($('clockTime').value || '').trim();
    if (!/^\d{1,2}:\d{2}$/.test(t)) {
      showMsg($('jgErr'), 'Format horaire HH:MM requis');
      return;
    }
    const pool = ((schedule.between_tracks || {}).jingle_ids) || [];
    schedule.clock = (schedule.clock || []).concat([{
      time: t,
      jingle_ids: pool.slice(),
      pick: $('btPick').value || 'sequential',
      days: [1, 2, 3, 4, 5, 6, 7],
    }]);
    $('clockTime').value = '';
    renderJingleLists();
  });

  $('btnSaveJingles') && $('btnSaveJingles').addEventListener('click', async () => {
    showMsg($('jgErr'), '');
    try {
      const bt = schedule.between_tracks || {};
      bt.enabled = $('btEnabled').checked;
      bt.every_n_songs = Number($('btEvery').value) || 3;
      bt.pick = $('btPick').value || 'random';
      schedule.between_tracks = bt;
      if (!Array.isArray(schedule.favorites)) schedule.favorites = [];
      await api('POST', '/jingles/schedule', { schedule });
      await refreshJingles();
    } catch (e) {
      showMsg($('jgErr'), e.message || 'Enregistrement impossible');
    }
  });

  // —— Diffusion ——
  async function refreshStream() {
    const data = await api('GET', '/stream/config');
    const c = data.config || {};
    if ($('stProtocol')) $('stProtocol').value = c.protocol || 'icecast';
    if ($('stHost')) $('stHost').value = c.host || '';
    if ($('stPort')) $('stPort').value = String(c.port || 8000);
    if ($('stMount')) $('stMount').value = c.mount || '/stream';
    if ($('stUser')) $('stUser').value = c.username || 'source';
    if ($('stPass')) {
      $('stPass').value = c.has_password ? '••••••••' : '';
      passwordDirty = false;
    }
    if ($('stBitrate')) $('stBitrate').value = String(c.bitrate_kbps || 128);
    if ($('stFfmpeg')) $('stFfmpeg').value = c.ffmpeg_path || '';
    if ($('stSsl')) $('stSsl').checked = !!c.ssl;
    await pollStatus();
  }

  function streamPayload() {
    const payload = {
      protocol: $('stProtocol').value,
      host: $('stHost').value.trim(),
      port: Number($('stPort').value) || 8000,
      mount: $('stMount').value.trim() || '/stream',
      username: $('stUser').value.trim() || 'source',
      bitrate_kbps: Number($('stBitrate').value) || 128,
      ffmpeg_path: $('stFfmpeg').value.trim(),
      ssl: $('stSsl').checked,
      format: 'mp3',
    };
    if (passwordDirty) payload.password = $('stPass').value;
    return payload;
  }

  $('stPass') && $('stPass').addEventListener('input', () => { passwordDirty = true; });

  $('btnSaveStream') && $('btnSaveStream').addEventListener('click', async () => {
    showMsg($('stErr'), '');
    try {
      await api('POST', '/stream/config', { config: streamPayload() });
      passwordDirty = false;
      await refreshStream();
    } catch (e) {
      showMsg($('stErr'), e.message || 'Enregistrement impossible');
    }
  });

  $('btnTestStream') && $('btnTestStream').addEventListener('click', async () => {
    showMsg($('stErr'), '');
    try {
      const data = await api('POST', '/stream/test', { config: streamPayload() });
      if (data.warning) showMsg($('stErr'), data.warning);
      else if ($('stStatus')) {
        $('stStatus').className = 'stream-status';
        $('stStatus').textContent = 'Test OK' + (data.ffmpeg_path ? ' · ' + data.ffmpeg_path : '');
      }
    } catch (e) {
      showMsg($('stErr'), e.message || 'Test échoué');
    }
  });

  $('btnStartStream') && $('btnStartStream').addEventListener('click', async () => {
    showMsg($('stErr'), '');
    try {
      await api('POST', '/stream/config', { config: streamPayload() });
      const st = await api('POST', '/stream/start', {});
      if (st.error) showMsg($('stErr'), st.error);
      renderNow(st);
    } catch (e) {
      showMsg($('stErr'), e.message || 'Démarrage impossible');
    }
  });

  $('btnStopStream') && $('btnStopStream').addEventListener('click', async () => {
    const st = await api('POST', '/stream/stop', {});
    renderNow(st);
  });

  $('btnRadioPlay') && $('btnRadioPlay').addEventListener('click', async () => {
    const st = await api('POST', '/radio/play', { stream: false });
    renderNow(st);
  });
  $('btnRadioPause') && $('btnRadioPause').addEventListener('click', async () => {
    try {
      const st = await api('POST', '/radio/pause', {});
      if (st.error) showMsg($('plErr') || $('stErr') || $('npMeta'), st.error);
      renderNow(st);
    } catch (e) {
      showMsg($('plErr') || $('stErr'), e.message || 'Pause impossible');
    }
  });
  $('btnRadioSkip') && $('btnRadioSkip').addEventListener('click', async () => {
    const st = await api('POST', '/radio/skip', {});
    renderNow(st);
  });
  $('btnRadioStop') && $('btnRadioStop').addEventListener('click', async () => {
    const st = await api('POST', '/radio/stop', {});
    renderNow(st);
  });

  // Exposé pour app.js après ouverture studio
  window.TTRadio = {
    boot() {
      startStatusPoll();
      refreshPlaylist().catch(() => {});
    },
    switchTab,
  };
})();
