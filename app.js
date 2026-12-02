const $ = (id) => document.getElementById(id);
const logEl = $('log');
function log(msg){ logEl.textContent += msg + "\n"; logEl.scrollTop = logEl.scrollHeight; }

let dirHandle = null;
const REPO_ZIP = 'https://github.com/danilodauria/danilodauria.github.io/archive/refs/heads/main.zip';
const REPO_API = 'https://api.github.com/repos/danilodauria/danilodauria.github.io/commits/main';

async function pickDirectory(){
  try {
    dirHandle = await window.showDirectoryPicker({ mode:'readwrite' });
    $('target').textContent = 'Cartella selezionata: ' + dirHandle.name;
    $('btnPrepare').disabled = false;
    $('btnUpdate').disabled = false;
    $('btnVerify').disabled = false;
    log('Cartella selezionata: ' + dirHandle.name);
  } catch (e) {
    log('Selezione annullata o non supportata: ' + e.message);
  }
}

async function clearDir(handle){
  for await (const [name, entry] of handle.entries()) {
    await handle.removeEntry(name, { recursive: entry.kind === 'directory' });
  }
}

async function ensureDir(handle, path){
  const parts = path.split('/').filter(Boolean);
  let cur = handle;
  for (const p of parts) cur = await cur.getDirectoryHandle(p, { create:true });
  return cur;
}

async function writeFile(handle, path, data){
  const parts = path.split('/').filter(Boolean);
  const name = parts.pop();
  const dir = await ensureDir(handle, parts.join('/'));
  const fh = await dir.getFileHandle(name, { create:true });
  const w = await fh.createWritable();
  await w.write(data);
  await w.close();
}

async function fetchCommit(){
  const r = await fetch(REPO_API, { headers: { 'Accept':'application/vnd.github+json' } });
  if (!r.ok) throw new Error('GitHub API: ' + r.status);
  const j = await r.json();
  return j.sha;
}

async function fetchRepo(){
  log('Scarico il repository da GitHub...');
  const r = await fetch(REPO_ZIP);
  if (!r.ok) throw new Error('Download zip: ' + r.status);
  const buf = await r.arrayBuffer();
  log('Download completato (' + (buf.byteLength/1048576).toFixed(1) + ' MB). Estraggo...');
  const unzipped = fflate.unzipSync(new Uint8Array(buf));
  // strip top-level folder
  const files = {};
  for (const [k, v] of Object.entries(unzipped)) {
    const parts = k.split('/');
    parts.shift(); // remove repo-main/
    const path = parts.join('/');
    if (!path || path.endsWith('/')) continue;
    files[path] = v;
  }
  return files;
}

function makeLaunchers(){
  const win = `@echo off\r\nrem Portatile - apre il sito dal disco.\r\nset DOVE=%~dp0\r\nwhere py >nul 2>nul && (py "%DOVE%strumenti\\portatile.py" --apri & goto :eof)\r\nwhere python >nul 2>nul && (python "%DOVE%strumenti\\portatile.py" --apri & goto :eof)\r\nstart "" "%DOVE%index.html"\r\n`;
  const mac = `#!/bin/sh\n# Portatile - apre il sito dal disco.\nDOVE=$(cd "$(dirname "$0")" && pwd)\nif command -v python3 >/dev/null 2>&1; then\n  exec python3 "$DOVE/strumenti/portatile.py" --apri\nfi\nopen "$DOVE/index.html"\n`;
  const linux = `#!/bin/sh\n# Portatile - apre il sito dal disco.\nDOVE=$(cd "$(dirname "$0")" && pwd)\nif command -v python3 >/dev/null 2>&1; then\n  exec python3 "$DOVE/strumenti/portatile.py" --apri\nfi\nxdg-open "$DOVE/index.html" 2>/dev/null || true\n`;
  return { 'AVVIA-Windows.cmd': new TextEncoder().encode(win),
           'avvia-mac.command': new TextEncoder().encode(mac),
           'avvia-linux.sh': new TextEncoder().encode(linux) };
}

function makeManual(){
  const html = `<!doctype html><html lang="it"><head><meta charset="utf-8"><title>Libretto Portatile</title></head><body style="font-family:sans-serif;max-width:720px;margin:2rem auto;line-height:1.6">
<h1>Libretto Portatile</h1>
<p>Questa copia è stata creata dalla PWA Portatile. Per aprirla offline, apri <code>index.html</code> dalla cartella del clone con il file manager.</p>
<h2>Aggiornamento</h2>
<p>Ricollega il supporto e usa la PWA per controllare gli aggiornamenti. Il clone viene sostituito con l'ultima versione del sito.</p>
<h2>Contenuti</h2>
<p>Il sito e i suoi contenuti restano di Danilo D'Auria, licenza CC BY-NC-SA 4.0.</p>
</body></html>`;
  return new TextEncoder().encode(html);
}

async function prepareClone(){
  if (!dirHandle) { log('Seleziona prima una cartella.'); return; }
  try {
    log('Preparo il clone (svuoto la cartella)...');
    await clearDir(dirHandle);
    const files = await fetchRepo();
    const count = Object.keys(files).length;
    log('File da scrivere: ' + count);
    let done = 0;
    for (const [path, data] of Object.entries(files)) {
      await writeFile(dirHandle, path, data);
      done++;
      if (done % 50 === 0) log('Scritti ' + done + '/' + count);
    }
    // launchers
    const launchers = makeLaunchers();
    for (const [name, data] of Object.entries(launchers)) await writeFile(dirHandle, name, data);
    // manual
    await writeFile(dirHandle, 'libretto-portatile.html', makeManual());
    // commit marker
    const sha = await fetchCommit();
    await writeFile(dirHandle, '.portatile-commit', new TextEncoder().encode(sha + '\n'));
    // archive
    log('Creo archivio zip...');
    const archDir = await ensureDir(dirHandle, 'archivi');
    const stamp = new Date().toISOString().slice(0,10);
    const zipName = 'sito-' + stamp + '.zip';
    const zipData = fflate.zipSync(files);
    const fh = await archDir.getFileHandle(zipName, { create:true });
    const w = await fh.createWritable(); await w.write(zipData); await w.close();
    log('Clone pronto. Commit: ' + sha.slice(0,9));
    log('File totali: ' + (count + Object.keys(launchers).length + 2));
  } catch (e) {
    log('ERRORE: ' + e.message);
  }
}

async function checkUpdate(){
  if (!dirHandle) { log('Seleziona prima una cartella.'); return; }
  try {
    // read local commit
    let local = '';
    try {
      const fh = await dirHandle.getFileHandle('.portatile-commit');
      const f = await fh.getFile();
      local = (await f.text()).trim();
    } catch(e) { local = ''; }
    const remote = await fetchCommit();
    if (!local) {
      log('Nessun marker locale. Esegui "Prepara clone".');
      return;
    }
    if (local === remote) {
      log('Già aggiornato (commit ' + remote.slice(0,9) + ').');
    } else {
      log('Aggiornamento disponibile: ' + local.slice(0,9) + ' -> ' + remote.slice(0,9));
      log('Esegui di nuovo "Prepara clone" per sostituire il clone.');
    }
  } catch (e) {
    log('ERRORE: ' + e.message);
  }
}

async function verifyClone(){
  if (!dirHandle) { log('Seleziona prima una cartella.'); return; }
  try {
    let local = '';
    try {
      const fh = await dirHandle.getFileHandle('.portatile-commit');
      const f = await fh.getFile();
      local = (await f.text()).trim();
    } catch(e) { local = ''; }
    const remote = await fetchCommit();
    log('Verifica clone...');
    log('Commit locale: ' + (local || '(assente)'));
    log('Commit GitHub: ' + remote);
    if (local && local === remote) log('Commit allineato.'); else if (local) log('ATTENZIONE: commit diverso.');
    // count files
    let count = 0;
    async function walk(h){
      for await (const [name, entry] of h.entries()){
        if (entry.kind === 'directory') await walk(entry);
        else count++;
      }
    }
    await walk(dirHandle);
    log('File presenti sul supporto: ' + count);
    for (const name of ['AVVIA-Windows.cmd','avvia-mac.command','avvia-linux.sh','libretto-portatile.html']) {
      try { await dirHandle.getFileHandle(name); log('OK: ' + name); }
      catch(e){ log('MANCANTE: ' + name); }
    }
    log('Verifica terminata.');
  } catch (e) {
    log('ERRORE: ' + e.message);
  }
}

$('btnPick').addEventListener('click', pickDirectory);
$('btnPrepare').addEventListener('click', prepareClone);
$('btnUpdate').addEventListener('click', checkUpdate);
$('btnVerify').addEventListener('click', verifyClone);
$('btnManual').addEventListener('click', () => window.open('libretto-portatile.html','_blank'));
