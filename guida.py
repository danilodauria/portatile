#!/usr/bin/env python3
"""Procedura guidata di Portatile: dispositivi connessi, conferma, copia, verifica.

Modulo caricato da portatile.py (che passa sé stesso in P). Usa solo la libreria
standard: tkinter per la finestra (se c'è) e il terminale come alternativa.

Autore: Danilo D'Auria - licenza MIT.
"""
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import threading
import traceback
import urllib.request

P = None


FILESYSTEM_FINTI = (
    "proc", "sysfs", "devtmpfs", "devpts", "tmpfs", "cgroup", "cgroup2", "overlay",
    "autofs", "mqueue", "debugfs", "tracefs", "securityfs", "pstore", "bpf",
    "hugetlbfs", "fusectl", "configfs", "ramfs", "rpc_pipefs", "nsfs", "efivarfs",
    "binfmt_misc", "squashfs", "fuse.gvfsd-fuse", "fuse.portal")


def _testo_spazio(byte):
    if byte >= 1073741824:
        return "%.1f GB" % (byte / 1073741824.0)
    return "%.0f MB" % (byte / 1048576.0)


def _dispositivo(nome, percorso, tipo, etichetta="", totale=0, libero=0):
    return {"nome": nome, "percorso": percorso, "tipo": tipo, "etichetta": etichetta,
            "totale": totale, "libero": libero,
            "scrivibile": os.access(percorso, os.W_OK),
            "preparato": (os.path.isfile(os.path.join(percorso, "AVVIA-Windows.cmd"))
                          or os.path.isdir(os.path.join(percorso, P.NOME_SITO)))}


def _spazio(percorso):
    try:
        uso = shutil.disk_usage(percorso)
        return uso.total, uso.free
    except OSError:
        return 0, 0


def _dispositivi_linux():
    """Elenca i dischi montati leggendo lsblk (o, in mancanza, /proc/mounts)."""
    elenco = []
    visti = set()
    try:
        esito = subprocess.run(
            ["lsblk", "-J", "-b", "-o", "NAME,LABEL,MOUNTPOINT,FSTYPE,SIZE,RM,TRAN,MODEL"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=10)
        dati = json.loads(P.decodifica(esito.stdout)) if esito.returncode == 0 else {}
    except (OSError, ValueError, subprocess.SubprocessError):
        dati = {}

    def visita(nodi):
        for nodo in nodi or []:
            visita(nodo.get("children"))
            esterno = str(nodo.get("rm", 0)).lower() in ("1", "true")
            punto = nodo.get("mountpoint") or ""
            fstype = (nodo.get("fstype") or "").lower()
            if not punto or fstype in FILESYSTEM_FINTI:
                continue
            if punto.startswith(("/snap", "/proc", "/sys", "/dev", "/run/user", "/var/snap")):
                continue
            if punto in visti:
                continue
            visti.add(punto)
            if (str(nodo.get("tran") or "").lower() == "usb"
                    or punto.startswith(("/media/", "/run/media/", "/mnt/"))):
                esterno = True
            totale, libero = _spazio(punto)
            nome = (nodo.get("label") or nodo.get("model") or nodo.get("name") or punto).strip()
            elenco.append(_dispositivo(nome or punto, punto, "esterno" if esterno else "interno",
                                       nodo.get("name", ""), totale, libero))

    visita(dati.get("blockdevices"))
    if not elenco:
        try:
            with open("/proc/mounts", encoding="utf-8", errors="replace") as file:
                for riga in file:
                    pezzi = riga.split()
                    if len(pezzi) < 3:
                        continue
                    punto, fstype = pezzi[1], pezzi[2].lower()
                    if fstype in FILESYSTEM_FINTI:
                        continue
                    if punto.startswith(("/proc", "/sys", "/dev", "/snap", "/run")):
                        continue
                    if punto in visti or not os.path.isdir(punto):
                        continue
                    visti.add(punto)
                    totale, libero = _spazio(punto)
                    esterno = punto.startswith(("/media/", "/run/media/", "/mnt/"))
                    elenco.append(_dispositivo(punto, punto, "esterno" if esterno else "interno",
                                               pezzi[0], totale, libero))
        except OSError:
            pass
    return elenco


def _dispositivi_windows():
    """Elenca le unità di Windows (esterne e interne) con spazio libero."""
    elenco = []
    comando = [
        "powershell", "-NoProfile", "-Command",
        "Get-CimInstance Win32_LogicalDisk | Where-Object {$_.DriveType -in 2,3} | "
        "ForEach-Object { '{0}|{1}|{2}|{3}|{4}' -f $_.DeviceID,$_.VolumeName,"
        "$_.DriveType,$_.Size,$_.FreeSpace }"]
    try:
        esito, testo = P.comando_esterno(comando)
    except OSError:
        esito, testo = 1, ""
    if esito == 0:
        for riga in testo.splitlines():
            pezzi = riga.strip().split("|")
            if len(pezzi) < 5 or not pezzi[0].endswith(":"):
                continue
            try:
                totale = int(pezzi[3] or 0)
                libero = int(pezzi[4] or 0)
            except ValueError:
                continue
            if totale == 0:
                continue
            punto = pezzi[0] + "\\"
            nome = pezzi[1].strip() or ("Unità " + pezzi[0])
            tipo = "esterno" if pezzi[2] == "2" else "interno"
            elenco.append(_dispositivo(nome, punto, tipo, pezzi[0], totale, libero))
    if not elenco:
        for lettera in "CDEFGHIJKLMNOPQRSTUVWXYZ":
            punto = lettera + ":\\"
            if not os.path.isdir(punto):
                continue
            totale, libero = _spazio(punto)
            if totale == 0:
                continue
            elenco.append(_dispositivo("Unità " + lettera, punto,
                                       "esterno" if lettera > "C" else "interno",
                                       punto, totale, libero))
    return elenco


def _dispositivi_altro():
    """Dischi e volumi su macOS o altri sistemi senza lsblk."""
    elenco = []
    punti = ["/"]
    for base in ("/Volumes", "/media", "/mnt"):
        if os.path.isdir(base):
            try:
                for nome in sorted(os.listdir(base)):
                    punti.append(os.path.join(base, nome))
            except OSError:
                pass
    visti = set()
    for punto in punti:
        if punto in visti or not os.path.isdir(punto):
            continue
        visti.add(punto)
        totale, libero = _spazio(punto)
        if totale == 0:
            continue
        esterno = punto != "/"
        elenco.append(_dispositivo(os.path.basename(punto) or punto, punto,
                                   "esterno" if esterno else "interno", punto, totale, libero))
    return elenco


def dispositivi_connessi(unita=""):
    """Tutti i dispositivi interni ed esterni collegati adesso, esterni in cima."""
    if os.name == "nt":
        elenco = _dispositivi_windows()
    elif sys.platform == "darwin":
        elenco = _dispositivi_altro()
    else:
        elenco = _dispositivi_linux()
    elenco.sort(key=lambda voce: (voce["tipo"] != "esterno", voce["percorso"]))
    if unita:
        radice = P.normalizza(unita)
        if os.path.isdir(radice) and not any(
                os.path.abspath(voce["percorso"]) == radice for voce in elenco):
            totale, libero = _spazio(radice)
            elenco.insert(0, _dispositivo(radice, radice,
                                          "interno" if radice == os.path.abspath(os.sep) else "esterno",
                                          "", totale, libero))
    return elenco


def controlli_ambiente():
    """Controlli di partenza: Python, Git e rete verso GitHub."""
    voci = []
    versione = sys.version_info
    voci.append(("Python", versione >= (3, 8), "%d.%d.%d" % versione[:3]))
    git_ok, git_info = False, "git non trovato"
    try:
        esito, testo = P.comando_esterno(["git", "--version"])
        if esito == 0:
            git_ok = True
            git_info = testo.strip()
    except OSError:
        pass
    voci.append(("Git", git_ok, git_info))
    rete = False
    try:
        richiesta = urllib.request.Request("https://github.com/danilodauria/danilodauria.github.io",
                                           headers={"User-Agent": "Portatile"})
        with urllib.request.urlopen(richiesta, timeout=6):
            rete = True
    except Exception:
        rete = False
    voci.append(("Rete verso GitHub", rete,
                 "raggiungibile" if rete else "non raggiungibile adesso"))
    return voci


def contenuto_copia():
    """La copia completa: niente viene escluso."""
    return [
        "Clone completo del sito con tutta la storia di Git (%s/)" % P.NOME_SITO,
        "GitHub offline: tutti i rami e le etichette (%s/%s)" % (P.CARTELLA_SPECCHIO, P.SPECCHIO),
        "Pacchetto unico con la storia (.bundle) e sua impronta sha256",
        "Archivio zip del giorno e sua impronta sha256 (%s/)" % P.NOME_ARCHIVI,
        "Motore incluso: strumenti/portatile.py (funziona su Windows e Linux)",
        "Lanciatori: AVVIA-Windows.cmd e avvia-linux.sh",
        "Libretto di istruzioni in PDF e in HTML",
    ]


def wizard_gui(unita="", parent=None):
    """Procedura guidata a finestre: controlli, dispositivi, conferma, esecuzione, fine."""
    principale = parent is None
    try:
        import tkinter as tk
        from tkinter import filedialog
        finestra = tk.Tk() if principale else tk.Toplevel(parent)
    except Exception as errore:
        print("La finestra grafica non è disponibile (%s)." % errore)
        print("Uso la procedura guidata a schermo (terminale).")
        return guida_terminale(unita)
    finestra.title("Portatile %s — procedura guidata" % P.VERSIONE)
    finestra.geometry("820x660")
    finestra.configure(bg="#fbf6ee")
    stato = {"pagina": 0, "destinazione": P.normalizza(unita) if unita else "",
             "dispositivi": [], "lavoro": None, "log": "", "esito": None}

    testa = tk.Frame(finestra, bg="#14232e", padx=16, pady=12)
    testa.pack(fill="x")
    tk.Label(testa, text="Portatile · procedura guidata", bg="#14232e", fg="#ffffff",
             font=("Segoe UI", 15, "bold")).pack(anchor="w")
    tk.Label(testa, text="Cinque passi: controlli, dispositivo, conferma, copia, verifica",
             bg="#14232e", fg="#d8e2ea", font=("Segoe UI", 10)).pack(anchor="w")
    passo = tk.Label(finestra, bg="#fbf6ee", fg="#96330a",
                     font=("Segoe UI", 10, "bold"), anchor="w", padx=12, pady=8)
    passo.pack(fill="x")
    corpo = tk.Frame(finestra, bg="#fbf6ee", padx=14)
    corpo.pack(fill="both", expand=True)
    naviga = tk.Frame(finestra, bg="#fbf6ee", padx=12, pady=10)
    naviga.pack(fill="x")
    btn_indietro = tk.Button(naviga, text="‹ Indietro", width=14)
    btn_indietro.pack(side="left")
    btn_chiudi = tk.Button(naviga, text="Chiudi", width=12, command=finestra.destroy)
    btn_chiudi.pack(side="right")
    btn_avanti = tk.Button(naviga, text="Avanti ›", width=16)
    btn_avanti.pack(side="right", padx=6)
    registro = None

    def mostra():
        nonlocal registro
        for figlio in corpo.winfo_children():
            figlio.destroy()
        registro = None
        pagina = stato["pagina"]
        titoli = ["Passo 1 di 5 — Controlli del computer",
                  "Passo 2 di 5 — Dove salvare: dispositivi connessi",
                  "Passo 3 di 5 — Conferma della copia completa",
                  "Passo 4 di 5 — Preparazione, copia e verifica",
                  "Passo 5 di 5 — Copia pronta"]
        passo.configure(text=titoli[pagina])
        btn_indietro.configure(state="normal" if pagina in (1, 2) else "disabled")
        btn_avanti.configure(state="normal")
        if pagina == 0:
            controlli = controlli_ambiente()
            tk.Label(corpo, text="Prima di cominciare controllo gli strumenti necessari.",
                     bg="#fbf6ee", anchor="w").pack(fill="x", pady=(0, 8))
            for nome, ok, dettaglio in controlli:
                tk.Label(corpo, text="%s  %s — %s" % ("[OK]" if ok else "[!!]", nome, dettaglio),
                         bg="#fbf6ee", fg="#2a7043" if ok else "#b42318",
                         anchor="w", font=("Segoe UI", 10, "bold")).pack(fill="x", pady=2)
            tk.Label(corpo, text="Serve Git per il clone e per il GitHub offline. "
                                 "La rete serve adesso; dopo, la copia si apre anche senza Internet.",
                     bg="#fbf6ee", fg="#4f5c68", justify="left", wraplength=740,
                     anchor="w").pack(fill="x", pady=(8, 0))
            if not all(ok for _, ok, _ in controlli):
                btn_avanti.configure(state="disabled")
        elif pagina == 1:
            stato["dispositivi"] = dispositivi_connessi(stato["destinazione"])
            tk.Label(corpo, text="Scegli il disco esterno o interno, oppure una cartella. "
                                 "La copia va nella radice scelta, in una struttura sua.",
                     bg="#fbf6ee", anchor="w").pack(fill="x", pady=(0, 6))
            elenco = tk.Listbox(corpo, height=9, font=("Consolas", 9), activestyle="dotbox")
            elenco.pack(fill="x")
            for indice, voce in enumerate(stato["dispositivi"]):
                elenco.insert("end", "%d) [%s] %s — %s  (libero %s su %s)%s" % (
                    indice + 1, "esterno" if voce["tipo"] == "esterno" else "interno",
                    voce["nome"], voce["percorso"], _testo_spazio(voce["libero"]),
                    _testo_spazio(voce["totale"]),
                    " — già preparato" if voce["preparato"] else ""))
                if os.path.abspath(voce["percorso"]) == os.path.abspath(stato["destinazione"]):
                    elenco.selection_set(indice)
                    elenco.see(indice)
            if not stato["dispositivi"]:
                elenco.insert("end", "(nessun dispositivo trovato: usa «Scegli una cartella…»)")
            riga = tk.Frame(corpo, bg="#fbf6ee")
            riga.pack(fill="x", pady=8)
            tk.Button(riga, text="Aggiorna elenco", command=mostra).pack(side="left")
            tk.Button(riga, text="Scegli una cartella…",
                      command=lambda: scegli_cartella()).pack(side="left", padx=6)
            scelta_label = tk.Label(corpo, text="", bg="#fbf6ee", fg="#1c2730",
                                    font=("Segoe UI", 10, "bold"), anchor="w",
                                    wraplength=740, justify="left")
            scelta_label.pack(fill="x")

            def aggiorna_scelta(*_):
                scelta = elenco.curselection()
                if scelta and scelta[0] < len(stato["dispositivi"]):
                    stato["destinazione"] = stato["dispositivi"][scelta[0]]["percorso"]
                scelta_label.configure(
                    text="Destinazione: " + stato["destinazione"] if stato["destinazione"]
                    else "Nessuna destinazione scelta.")
                btn_avanti.configure(state="normal" if stato["destinazione"] else "disabled")

            def scegli_cartella():
                cartella = filedialog.askdirectory(title="Scegli il disco o la cartella di arrivo")
                if not cartella:
                    return
                stato["destinazione"] = P.normalizza(cartella)
                elenco.selection_clear(0, "end")
                for indice, voce in enumerate(stato["dispositivi"]):
                    if os.path.abspath(voce["percorso"]) == os.path.abspath(stato["destinazione"]):
                        elenco.selection_set(indice)
                        elenco.see(indice)
                aggiorna_scelta()

            elenco.bind("<<ListboxSelect>>", aggiorna_scelta)
            aggiorna_scelta()
            elenco.focus_set()
        elif pagina == 2:
            destinazione = stato["destinazione"]
            tk.Label(corpo, text="Destinazione scelta: " + destinazione, bg="#fbf6ee",
                     font=("Segoe UI", 10, "bold"), anchor="w", wraplength=740,
                     justify="left").pack(fill="x", pady=(0, 4))
            totale, libero = _spazio(destinazione)
            esiste = os.path.isdir(destinazione)
            scrivibile = esiste and P.unita_pronta(destinazione)
            necessario = P.spazio_necessario(destinazione) if esiste else 0
            if not esiste:
                problema = "NON disponibile: la cartella non esiste"
            elif not scrivibile:
                problema = "NON disponibile o in sola lettura"
            elif libero < necessario:
                problema = "spazio insufficiente: servono almeno %s" % _testo_spazio(necessario)
            else:
                problema = ""
            pronto = not problema
            tk.Label(corpo, text="Spazio: %s liberi su %s · %s" % (
                _testo_spazio(libero), _testo_spazio(totale),
                "scrivibile" if pronto else problema),
                bg="#fbf6ee", fg="#2a7043" if pronto else "#b42318", anchor="w").pack(fill="x")
            tk.Label(corpo, text="Cosa viene copiato (tutto, senza escludere nulla):",
                     bg="#fbf6ee", anchor="w").pack(fill="x", pady=(12, 4))
            for voce in contenuto_copia():
                tk.Label(corpo, text="  • " + voce, bg="#fbf6ee", anchor="w",
                         justify="left", wraplength=740).pack(fill="x")
            if os.path.isdir(P.cartella_lavoro(destinazione)):
                tk.Label(corpo, text="In questa destinazione c'è già una copia: il clone e il "
                                     "GitHub offline vengono aggiornati, senza cancellare altro.",
                         bg="#fbf6ee", fg="#96330a", anchor="w", wraplength=740,
                         justify="left").pack(fill="x", pady=(10, 0))
            stampa = tk.BooleanVar(value=False)
            tk.Checkbutton(corpo, variable=stampa, bg="#fbf6ee", anchor="w",
                           text="Confermo: prepara la copia completa nella destinazione scelta.",
                           command=lambda: btn_avanti.configure(
                               state="normal" if stampa.get() and pronto else "disabled")
                           ).pack(fill="x", pady=(14, 0))
            btn_avanti.configure(state="disabled")
        elif pagina == 3:
            registro = tk.Text(corpo, height=16, bg="#1c2730", fg="#ecf1f4",
                               insertbackground="#ecf1f4", font=("Consolas", 9), wrap="word")
            registro.pack(fill="both", expand=True)
            stato["log"] = ""
            btn_indietro.configure(state="disabled")
            btn_avanti.configure(state="disabled")
            avvia_lavoro()
        elif pagina == 4:
            esito = stato["esito"] or {}
            riuscita = esito.get("copia") == 0 and esito.get("verifica") == 0
            tk.Label(corpo, text="La copia è pronta e verificata." if riuscita
                     else "La copia non è completa: guarda le righe del registro.",
                     bg="#fbf6ee", fg="#2a7043" if riuscita else "#b42318",
                     font=("Segoe UI", 12, "bold"), anchor="w", wraplength=740,
                     justify="left").pack(fill="x", pady=(4, 10))
            tk.Label(corpo, text="Destinazione: %s\nApri il sito con «Apri il sito adesso» "
                                 "(oppure doppio clic su AVVIA-Windows.cmd su Windows, "
                                 "sh avvia-linux.sh su Debian/Ubuntu)." % stato["destinazione"],
                     bg="#fbf6ee", anchor="w", justify="left", wraplength=740).pack(fill="x")
            if riuscita:
                tk.Button(corpo, text="Apri il sito adesso", bg="#b8400c", fg="#ffffff",
                          font=("Segoe UI", 11, "bold"), padx=14, pady=8,
                          command=apri_sito).pack(anchor="w", pady=16)
            else:
                tk.Button(corpo, text="Riprova", padx=14, pady=8,
                          command=riprova).pack(anchor="w", pady=16)
            btn_indietro.configure(state="disabled")
            btn_avanti.configure(state="disabled")

    def apri_sito():
        destinazione = stato["destinazione"]
        threading.Thread(target=lambda: P.apri(destinazione, aprire_browser=True),
                         daemon=True).start()

    def riprova():
        stato["esito"] = None
        stato["pagina"] = 3
        mostra()

    def avvia_lavoro():
        destinazione = stato["destinazione"]
        buffer = io.StringIO()
        blocco = threading.Lock()

        class Scrittore:
            """Raccoglie in modo sicuro le righe stampate dal lavoro in corso."""
            def write(self, testo):
                with blocco:
                    return buffer.write(testo)

            def flush(self):
                pass

        def testo_nuovo():
            with blocco:
                tutto = buffer.getvalue()
            if len(tutto) > len(stato["log"]):
                pezzo = tutto[len(stato["log"]):]
                stato["log"] = tutto
                return pezzo
            return ""

        def lavoro():
            esito = {"copia": 1, "verifica": 1}
            scrittore = Scrittore()
            try:
                with contextlib.redirect_stdout(scrittore), contextlib.redirect_stderr(scrittore):
                    esito["copia"] = P.prepara(destinazione, con_specchio=True)
                    scrittore.write("\n=== Verifica finale ===\n")
                    esito["verifica"] = P.verifica(destinazione)
            except Exception:
                scrittore.write("Errore: " + traceback.format_exc(limit=2) + "\n")
            stato["esito"] = esito

        stato["lavoro"] = threading.Thread(target=lavoro, daemon=True)
        stato["lavoro"].start()

        def scrivi_nuovo():
            if registro is not None and registro.winfo_exists():
                pezzo = testo_nuovo()
                if pezzo:
                    registro.insert("end", pezzo)
                    registro.see("end")

        def leggi():
            scrivi_nuovo()
            if stato["lavoro"].is_alive():
                finestra.after(200, leggi)
            else:
                scrivi_nuovo()
                btn_avanti.configure(state="normal")

        finestra.after(250, leggi)

    def indietro():
        if stato["pagina"] in (1, 2):
            stato["pagina"] -= 1
            mostra()

    def avanti():
        if stato["pagina"] == 3 and stato["esito"] is None:
            return
        if stato["pagina"] < 4:
            stato["pagina"] += 1
            mostra()

    btn_indietro.configure(command=indietro)
    btn_avanti.configure(command=avanti)
    mostra()
    if principale:
        finestra.mainloop()
    return 0


def _chiedi(testo, minuscolo=False):
    """Legge una risposta dal terminale; None se l'utente interrompe o chiude l'input."""
    try:
        risposta = input(testo).strip()
    except (EOFError, KeyboardInterrupt):
        print("")
        return None
    return risposta.lower() if minuscolo else risposta


def guida_terminale(unita=""):
    """La stessa procedura guidata, a schermo: utile senza finestre o da terminale."""
    print("=" * 64)
    print(" Portatile %s — procedura guidata" % P.VERSIONE)
    print("=" * 64)
    print("")
    print("Passo 1 di 5 — Controlli del computer")
    controlli = controlli_ambiente()
    for nome, ok, dettaglio in controlli:
        print("  [%s] %s: %s" % ("OK" if ok else "!!", nome, dettaglio))
    if not any(nome == "Git" and ok for nome, ok, _ in controlli):
        print("")
        print("Manca Git: installalo (Debian/Ubuntu: sudo apt install git) e riprova.")
        return 1

    destinazione = P.normalizza(unita) if unita else ""
    while True:
        print("")
        print("Passo 2 di 5 — Dispositivi connessi")
        elenco = dispositivi_connessi(destinazione)
        for indice, voce in enumerate(elenco, 1):
            print("  %d) [%s] %s — %s" % (indice, voce["tipo"], voce["nome"], voce["percorso"]))
            print("     libero %s su %s%s%s" % (
                _testo_spazio(voce["libero"]), _testo_spazio(voce["totale"]),
                " · già preparato" if voce["preparato"] else "",
                "" if voce["scrivibile"] else " · NON scrivibile"))
        print("  c) scegli una cartella a mano     r) aggiorna l'elenco     q) esci")
        if destinazione:
            print("  Invio = usa la destinazione già indicata: %s" % destinazione)
        risposta = _chiedi("  Scelta: ", minuscolo=True)
        if risposta is None:
            return 1
        if risposta == "q":
            return 1
        if risposta == "r":
            continue
        if risposta == "c":
            scelta = _chiedi("  Cartella o unità (es. /media/utente/PENNA o D:\\ ): ")
            if scelta is None:
                return 1
            if scelta:
                destinazione = P.normalizza(scelta)
            continue
        if not risposta and destinazione:
            break
        if risposta.isdigit() and 1 <= int(risposta) <= len(elenco):
            destinazione = elenco[int(risposta) - 1]["percorso"]
            break
        print("  Scelta non valida: scrivi un numero dell'elenco, c, r oppure q.")

    if not os.path.isdir(destinazione) or not P.unita_pronta(destinazione):
        print("")
        print("Destinazione non disponibile o non scrivibile: %s" % destinazione)
        return 1

    totale, libero = _spazio(destinazione)
    necessario = P.spazio_necessario(destinazione)
    if libero < necessario:
        print("")
        print("Spazio insufficiente: %.0f MB liberi, servono almeno %.0f MB."
              % (libero / 1048576.0, necessario / 1048576.0))
        return 1
    print("")
    print("Passo 3 di 5 — Conferma della copia completa")
    print("  Destinazione: %s" % destinazione)
    print("  Spazio: %s liberi su %s" % (_testo_spazio(libero), _testo_spazio(totale)))
    print("  Cosa viene copiato (tutto, senza escludere nulla):")
    for voce in contenuto_copia():
        print("    • " + voce)
    if os.path.isdir(P.cartella_lavoro(destinazione)):
        print("  Nota: c'è già una copia qui; clone e GitHub offline vengono aggiornati.")
    conferma = _chiedi("  Confermi? [s/N] ", minuscolo=True)
    if conferma is None:
        return 1
    if conferma not in ("s", "si", "sì", "y", "yes"):
        print("  Annullato: non ho copiato niente.")
        return 1

    print("")
    print("Passo 4 di 5 — Preparazione, copia e verifica")
    esito_copia = P.prepara(destinazione, con_specchio=True)
    print("")
    print("=== Verifica finale ===")
    esito_verifica = P.verifica(destinazione)

    print("")
    print("Passo 5 di 5 — Fine")
    if esito_copia == 0 and esito_verifica == 0:
        print("  La copia è pronta e verificata in: %s" % destinazione)
    else:
        print("  La copia non è completa: guarda le righe qui sopra.")
        return 1
    aprire = _chiedi("  Aprire il sito adesso dal disco? [S/n] ", minuscolo=True) or "n"
    if aprire in ("", "s", "si", "sì", "y", "yes"):
        P.apri(destinazione, aprire_browser=True)
    return 0


def wizard(unita="", terminale=False):
    """Avvia la procedura guidata: finestra grafica se c'è, altrimenti a schermo."""
    grafico = (os.name == "nt" or sys.platform == "darwin"
               or os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))
    if not terminale and grafico:
        return wizard_gui(unita)
    return guida_terminale(unita)
