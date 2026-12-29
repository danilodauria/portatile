# Portatile 1.3.1

Il tuo GitHub a casa: un clone di Git del sito su un supporto esterno (Hdd, Ssd o pendrive) che
si apre anche senza Internet, si aggiorna da GitHub, si copia su altri dischi e resta consultabile
per anni. Programma in Python, **solo libreria standard**, nessuna dipendenza.

- Sito e PWA: <https://danilodauria.github.io/portatile/>
- Release con i pacchetti: <https://github.com/danilodauria/portatile/releases/latest>
- Codice: licenza MIT · Contenuti: CC BY-NC-SA 4.0

## Mappa dei file

| File | A cosa serve |
| --- | --- |
| `portatile.py` | il programma intero: prepara, apre, aggiorna, verifica, ripara, cronologia, ripristino, GitHub offline, libretto PDF, credenziali, GUI |
| `guida.py` | la procedura guidata: controlli, elenco dei dispositivi connessi, conferma, esecuzione, finestra grafica o terminale |
| `index.html` | la pagina PWA (installabile) con le istruzioni e la copia del sito nel browser |
| `app.js` | la PWA: scrive **solo** dentro una sottocartella `Portatile`, con conferma e impronte |
| `styles.css` | l'aspetto della pagina |
| `sw.js` | service worker: la pagina si apre anche senza rete (`portatile-v6`) |
| `manifest.webmanifest`, `icon.svg`, `icon-192.png`, `icon-512.png`, `icon.ico` | installazione come app su Windows, macOS, Linux, Android, iOS |
| `libretto-portatile.html` | il libretto da leggere a schermo (quello in PDF lo scrive il programma) |
| `fflate.min.js` | unzip nel browser, per la PWA (licenza MIT, incluso) |
| `scripts/build-deb.sh` | costruisce il pacchetto Debian, con voce di menu, icona e dipendenze |
| `scripts/build-dmg.sh` | costruisce l'app macOS e il .dmg |
| `.github/workflows/build-release.yml` | compila .exe, .deb e .dmg a ogni etichetta `v*` e pubblica la release |
| `LICENSE` | licenza MIT del codice |
| `LICENZA-CONTENUTI.md` | licenza CC BY-NC-SA 4.0 dei contenuti |
| `VERSION` | numero di versione (1.3.1) |
| `prove/test_guida.py` | prove automatiche della procedura guidata, senza rete |

## Uso rapido

```bash
python3 portatile.py --guida                       # procedura guidata passo per passo
python3 portatile.py --login                       # credenziali Git del computer
python3 portatile.py --prepara --unita D:          # clone + GitHub offline + libretto
python3 portatile.py --apri --unita D:             # apre il sito dal disco
python3 portatile.py --aggiorna --unita D: --applica
python3 portatile.py --verifica --unita D:
python3 portatile.py --cronologia --unita D:
python3 portatile.py --github-offline --unita D:
python3 portatile.py --gui
```

`--aiuto` elenca tutto. Con `--unita` assente si usa `SITO_PORTATILE` o il disco da cui si lancia
il programma.

## Procedura guidata

`portatile --guida` (o il primo pulsante della finestra `--gui`) accompagna in cinque passi:

1. **Controlli**: Python, Git e rete verso GitHub.
2. **Dove salvare**: elenco dei dispositivi collegati, esterni e interni, con tipo, percorso e
   spazio libero; si può anche scegliere una cartella a mano. Con "Aggiorna elenco" si ripete il
   rilevamento dopo aver collegato il disco.
3. **Conferma**: riepilogo della copia completa, senza escludere nulla.
4. **Preparazione, copia e verifica**: clone con la storia, GitHub offline, pacchetto `.bundle`,
   archivio zip, motore incluso, lanciatori e libretto; poi `--verifica`.
5. **Fine**: esito e pulsante «Apri il sito adesso».

Se la finestra grafica non è disponibile (per esempio su un server o con Tkinter mancante) la
stessa procedura compare a schermo nel terminale (`--guida --terminale` la forza).

Il rilevamento dei dispositivi usa `lsblk` su Linux (ripiego su `/proc/mounts`), PowerShell su
Windows e i volumi montati su macOS.

## Cosa finisce sul supporto esterno

```
D:\
├─ strumenti\portatile.py         il motore incluso: apre e aggiorna la copia, Windows e Linux
├─ strumenti\guida.py             la procedura guidata, caricata dal motore
├─ danilodauria.github.io\        il clone di Git, con la storia
├─ backup-sito\sito.git\          il GitHub offline: rami, etichette, tutta la storia
├─ backup-sito\sito-AAAA-MM-GG.bundle   la storia in un file solo, verificato
├─ archivi\sito-AAAA-MM-GG.zip    il sito in un file, con impronta SHA-256
├─ AVVIA-Windows.cmd              doppio clic: apre il sito dal disco
├─ avvia-mac.command
├─ avvia-linux.sh
├─ libretto-portatile.pdf         il libretto, scritto dal programma
└─ libretto-portatile.html
```

## Credenziali

Il programma non chiede, non legge e non salva password. Per i repository privati usa il gestore
di credenziali di Git dello stesso computer — Windows Credential Manager (`manager`), libsecret
su Debian, Keychain su macOS. `--login` verifica che ci siano e, se mancano, le chiede una volta
sola; `--logout` le toglie. La parola non compare mai a schermo.

## Installazione

- **Windows 10/11**: `portatile-v1.3.1-windows.exe` (nessun Python richiesto).
- **Debian/Ubuntu/Mint**: `sudo apt install ./portatile-v1.3.1-linux.deb`, poi `portatile --guida`
  oppure `portatile --gui`.
- **macOS**: apri il `.dmg` e trascina Portatile in Applicazioni.
- **Da sorgente**: `python3 portatile.py --aiuto`, su qualsiasi sistema.

La pagina è anche una PWA: si installa da Chrome/Edge (computer), dal menu di Chrome (Android),
da Safari «Aggiungi alla schermata Home» (iPhone e iPad).

## Verifiche

```bash
python3 -m py_compile portatile.py guida.py
python3 portatile.py --versione
python3 prove/test_guida.py                       # prove della guida (serve Tkinter; display o xvfb-run)
python3 portatile.py --stato --unita D:
```

Autore: Danilo D'Auria · `danilodauria.site@gmail.com`.
