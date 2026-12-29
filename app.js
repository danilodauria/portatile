/* Portatile 1.3.0 — la PWA scrive solo dentro una sottocartella «Portatile».
   Autore: Danilo D'Auria · licenza MIT. */
const $ = (id) => document.getElementById(id);
const SOTTO_CARTELLA = 'Portatile';
const REPO_ZIP = 'https://github.com/danilodauria/danilodauria.github.io/archive/refs/heads/main.zip';
const REPO_API = 'https://api.github.com/repos/danilodauria/danilodauria.github.io/commits/main';
const MOTORE = 'https://raw.githubusercontent.com/danilodauria/portatile/main/portatile.py';
const GUIDA = 'https://raw.githubusercontent.com/danilodauria/portatile/main/guida.py';
const LANCIATORI = ['AVVIA-Windows.cmd', 'avvia-mac.command', 'avvia-linux.sh'];

let cartellaScelta = null;

function log(msg) {
  const el = $('log');
  el.textContent += msg + '\n';
  el.scrollTop = el.scrollHeight;
}
function avanzamento(percento, testo) {
  $('avanzamento').style.width = Math.max(0, Math.min(100, percento)) + '%';
  if (testo) $('target').textContent = testo;
}
function attiva(pulsanti) {
  for (const id of ['btnPrepare', 'btnUpdate', 'btnVerify']) {
    $(id).disabled = !pulsanti || !cartellaScelta;
  }
  $('btnPick').disabled = pulsanti === false;
}

async function scegliCartella() {
  if (!window.showDirectoryPicker) {
    log('Questo browser non permette di scegliere una cartella. Serve Chrome o Edge da computer.');
    return;
  }
  try {
    cartellaScelta = await window.showDirectoryPicker({ mode: 'readwrite' });
    $('target').textContent = 'Cartella scelta: ' + cartellaScelta.name +
      ' → la copia andrà in «' + SOTTO_CARTELLA + '».';
    log('Cartella scelta: ' + cartellaScelta.name);
    log('Scriverò solo dentro «' + SOTTO_CARTELLA + '»: il resto della cartella non viene toccato.');
    attiva(true);
  } catch (e) {
    log('Selezione annullata: ' + e.message);
  }
}

async function cartellaPortatile(crea) {
  return cartellaScelta.getDirectoryHandle(SOTTO_CARTELLA, { create: !!crea });
}

async function svuotaSoloPortatile(radice) {
  let quanti = 0;
  for await (const [nome, voce] of radice.entries()) {
    await radice.removeEntry(nome, { recursive: voce.kind === 'directory' });
    quanti++;
  }
  return quanti;
}

async function cartella(radice, percorso) {
  const pezzi = percorso.split('/').filter(Boolean);
  let attuale = radice;
  for (const pezzo of pezzi) attuale = await attuale.getDirectoryHandle(pezzo, { create: true });
  return attuale;
}

async function scrivi(radice, percorso, dati) {
  const pezzi = percorso.split('/').filter(Boolean);
  const nome = pezzi.pop();
  const dove = await cartella(radice, pezzi.join('/'));
  const file = await dove.getFileHandle(nome, { create: true });
  const scrittura = await file.createWritable();
  await scrittura.write(dati);
  await scrittura.close();
}

async function leggi(radice, percorso) {
  try {
    const pezzi = percorso.split('/').filter(Boolean);
    const nome = pezzi.pop();
    const dove = await cartella(radice, pezzi.join('/'));
    const file = await dove.getFileHandle(nome);
    return await (await file.getFile()).text();
  } catch (e) {
    return '';
  }
}

async function commitGitHub() {
  const risposta = await fetch(REPO_API, { headers: { Accept: 'application/vnd.github+json' } });
  if (!risposta.ok) throw new Error('GitHub risponde ' + risposta.status);
  return (await risposta.json()).sha;
}

async function scaricaSito() {
  log('Scarico il sito da GitHub (una volta sola)...');
  const risposta = await fetch(REPO_ZIP);
  if (!risposta.ok) throw new Error('Download non riuscito: ' + risposta.status);
  const dati = await risposta.arrayBuffer();
  log('Scaricati ' + (dati.byteLength / 1048576).toFixed(1) + ' MB. Estraggo...');
  const dentro = fflate.unzipSync(new Uint8Array(dati));
  const file = {};
  for (const [chiave, valore] of Object.entries(dentro)) {
    const pezzi = chiave.split('/');
    pezzi.shift();
    const percorso = pezzi.join('/');
    if (!percorso || percorso.endsWith('/')) continue;
    file[percorso] = valore;
  }
  return file;
}

function lanciatori() {
  const win = '@echo off\r\nrem Portatile — apre il sito dal disco.\r\nset DOVE=%~dp0\r\n' +
    'where py >nul 2>nul && (py "%DOVE%strumenti\\portatile.py" --apri & goto :eof)\r\n' +
    'where python >nul 2>nul && (python "%DOVE%strumenti\\portatile.py" --apri & goto :eof)\r\n' +
    'start "" "%DOVE%index.html"\r\n';
  const mac = '#!/bin/sh\n# Portatile — apre il sito dal disco.\nDOVE=$(cd "$(dirname "$0")" && pwd)\n' +
    'if command -v python3 >/dev/null 2>&1; then exec python3 "$DOVE/strumenti/portatile.py" --apri; fi\n' +
    'open "$DOVE/index.html"\n';
  const linux = '#!/bin/sh\n# Portatile — apre il sito dal disco.\nDOVE=$(cd "$(dirname "$0")" && pwd)\n' +
    'if command -v python3 >/dev/null 2>&1; then exec python3 "$DOVE/strumenti/portatile.py" --apri; fi\n' +
    'xdg-open "$DOVE/index.html" 2>/dev/null || true\n';
  const codifica = new TextEncoder();
  return {
    'AVVIA-Windows.cmd': codifica.encode(win),
    'avvia-mac.command': codifica.encode(mac),
    'avvia-linux.sh': codifica.encode(linux)
  };
}

function libretto() {
  const html = '<!doctype html><html lang="it"><head><meta charset="utf-8">' +
    '<title>Libretto Portatile</title><style>body{font-family:Georgia,serif;max-width:44rem;' +
    'margin:2rem auto;padding:0 1.2rem;line-height:1.6;color:#1d2733}code{background:#eef1f4;' +
    'padding:.1rem .3rem;border-radius:3px}</style></head><body>' +
    '<h1>Portatile — libretto</h1>' +
    '<p>Questa copia è stata preparata dalla PWA Portatile. Contiene il sito di ' +
    'danilodauria.github.io, il motore in strumenti/portatile.py e i lanciatori ' +
    'per aprirlo dal disco su Windows e Linux.</p>' +
    '<h2>Aprire il sito</h2><p>Windows: doppio clic su <code>AVVIA-Windows.cmd</code>. ' +
    'macOS: <code>avvia-mac.command</code>. Linux: <code>sh avvia-linux.sh</code>. ' +
    'Senza Python si può aprire <code>index.html</code>: si perde solo la ricerca locale.</p>' +
    '<h2>Aggiornare</h2><p>Ricollega il supporto, apri la PWA e premi «Controlla aggiornamenti», ' +
    'oppure usa il programma: <code>portatile --aggiorna --applica --unita D:</code>.</p>' +
    '<h2>GitHub offline</h2><p>La PWA copia il sito. Per avere anche la storia di Git serve il ' +
    'programma: <code>portatile --prepara --unita D:</code> crea <code>backup-sito/sito.git</code>, ' +
    'un repository da clonare senza Internet.</p>' +
    '<h2>Licenze</h2><p>Programma: MIT. Contenuti del sito: CC BY-NC-SA 4.0. ' +
    'Autore: Danilo D\'Auria.</p>' +
    '<a href="index.html" aria-label="Torna a Portatile" style="position:fixed;top:calc(8px + env(safe-area-inset-top,0px));left:calc(8px + env(safe-area-inset-left,0px));z-index:2147483647;background:#f2b33d;color:#14232e;font-weight:700;font-size:.9rem;padding:8px 14px;border-radius:99px;text-decoration:none;box-shadow:0 2px 8px rgba(0,0,0,.3);font-family:system-ui,sans-serif;min-height:36px;display:inline-flex;align-items:center;touch-action:manipulation;">&#8592; Portatile</a>' +
    '</body></html>';
  return new TextEncoder().encode(html);
}

async function sha256(dati) {
  const impronta = await crypto.subtle.digest('SHA-256', dati);
  return [...new Uint8Array(impronta)].map((b) => b.toString(16).padStart(2, '0')).join('');
}

async function prepara() {
  if (!cartellaScelta) { log('Scegli prima una cartella.'); return; }
  if (!$('conferma').checked) {
    log('Metti la spunta di conferma: così è chiaro che la sottocartella «' + SOTTO_CARTELLA + '» viene rifatta.');
    return;
  }
  attiva(false);
  try {
    const radice = await cartellaPortatile(true);
    const tolti = await svuotaSoloPortatile(radice);
    log('Svuotata solo la sottocartella «' + SOTTO_CARTELLA + '» (' + tolti + ' voci).');
    avanzamento(5, 'Scarico il sito...');
    const file = await scaricaSito();
    try {
      log('Scarico il motore aggiornato (apre il sito dal disco)...');
      const risposta = await fetch(MOTORE);
      if (risposta.ok) file['strumenti/portatile.py'] = new Uint8Array(await risposta.arrayBuffer());
      const seconda = await fetch(GUIDA);
      if (seconda.ok) file['strumenti/guida.py'] = new Uint8Array(await seconda.arrayBuffer());
    } catch (e) {
      log('Motore non scaricato: resta quello già incluso nel sito.');
    }
    const nomi = Object.keys(file);
    log('File da scrivere: ' + nomi.length);
    let fatti = 0;
    for (const [percorso, dati] of Object.entries(file)) {
      await scrivi(radice, percorso, dati);
      fatti++;
      if (fatti % 100 === 0) avanzamento(5 + (fatti / nomi.length) * 75, 'Scrivo ' + fatti + '/' + nomi.length + '...');
      if (fatti % 500 === 0) log('Scritti ' + fatti + '/' + nomi.length);
    }
    for (const [nome, dati] of Object.entries(lanciatori())) await scrivi(radice, nome, dati);
    await scrivi(radice, 'libretto-portatile.html', libretto());
    log('Creo l\'archivio zip del giorno...');
    const zip = fflate.zipSync(file);
    const giorno = new Date().toISOString().slice(0, 10);
    const nomeZip = 'sito-' + giorno + '.zip';
    await scrivi(radice, 'archivi/' + nomeZip, zip);
    const firma = await sha256(zip);
    await scrivi(radice, 'archivi/' + nomeZip + '.sha256', new TextEncoder().encode(firma + '  ' + nomeZip + '\n'));
    const commit = await commitGitHub();
    await scrivi(radice, '.portatile-commit', new TextEncoder().encode(commit + '\n'));
    avanzamento(100, 'Copia pronta: commit ' + commit.slice(0, 9));
    log('Copia pronta. Commit: ' + commit.slice(0, 9));
    log('Archivio: archivi/' + nomeZip + ' (sha256 ' + firma.slice(0, 16) + '…)');
    log('Apri il sito con AVVIA-Windows.cmd, avvia-mac.command o avvia-linux.sh.');
  } catch (e) {
    log('ERRORE: ' + e.message);
    avanzamento(0, 'Non riuscito: ' + e.message);
  } finally {
    attiva(true);
  }
}

async function controllaAggiornamenti() {
  if (!cartellaScelta) { log('Scegli prima una cartella.'); return; }
  attiva(false);
  try {
    const radice = await cartellaPortatile(false);
    const locale = (await leggi(radice, '.portatile-commit')).trim();
    const remoto = await commitGitHub();
    if (!locale) {
      log('Nessun segno di una copia precedente: usa «Prepara la copia».');
      return;
    }
    if (locale === remoto) {
      log('Già aggiornato: commit ' + remoto.slice(0, 9) + '.');
      avanzamento(100, 'Già aggiornato (' + remoto.slice(0, 9) + ').');
    } else {
      log('Novità disponibili: ' + locale.slice(0, 9) + ' → ' + remoto.slice(0, 9) + '.');
      log('Metti la spunta e premi «Prepara la copia» per sostituire solo la sottocartella.');
      avanzamento(50, 'Aggiornamento disponibile.');
    }
  } catch (e) {
    log('ERRORE: ' + e.message);
  } finally {
    attiva(true);
  }
}

async function verifica() {
  if (!cartellaScelta) { log('Scegli prima una cartella.'); return; }
  attiva(false);
  try {
    const radice = await cartellaPortatile(false);
    const locale = (await leggi(radice, '.portatile-commit')).trim();
    log('Commit della copia: ' + (locale || '(assente)'));
    let file = 0;
    async function conta(maniglia) {
      for await (const [, voce] of maniglia.entries()) {
        if (voce.kind === 'directory') await conta(voce); else file++;
      }
    }
    await conta(radice);
    log('File presenti: ' + file);
    for (const nome of [...LANCIATORI, 'libretto-portatile.html', 'index.html']) {
      const trovato = await leggi(radice, nome);
      log((trovato ? 'OK: ' : 'MANCANTE: ') + nome);
    }
    const archivi = await cartellaPortatile(true).then((r) => r.getDirectoryHandle('archivi', { create: true }));
    for await (const [nome, voce] of archivi.entries()) {
      if (voce.kind !== 'file' || !nome.endsWith('.zip')) continue;
      const atteso = (await leggi(radice, 'archivi/' + nome + '.sha256')).split(/\s+/)[0];
      if (!atteso) { log('Archivio senza impronta: ' + nome); continue; }
      const dati = await (await voce.getFile()).arrayBuffer();
      const firma = await sha256(dati);
      log((firma === atteso ? 'Impronta giusta: ' : 'IMPRONTA DIVERSA: ') + nome);
    }
    avanzamento(100, 'Verifica terminata.');
    log('Verifica terminata.');
  } catch (e) {
    log('ERRORE: ' + e.message);
  } finally {
    attiva(true);
  }
}

$('btnPick').addEventListener('click', scegliCartella);
$('btnPrepare').addEventListener('click', prepara);
$('btnUpdate').addEventListener('click', controllaAggiornamenti);
$('btnVerify').addEventListener('click', verifica);
