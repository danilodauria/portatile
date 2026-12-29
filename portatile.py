#!/usr/bin/env python3
"""Portatile: il tuo GitHub a casa, su un supporto esterno.

Un solo programma, senza dipendenze, che:
  - prepara l'unità esterna (Hdd, Ssd o pendrive): clone di Git del repository,
    specchio completo ("GitHub offline") con rami ed etichette, archivio zip del
    sito, pacchetto .bundle con tutta la storia, lanciatori e libretto;
  - apre il sito preso dall'unità esterna, con un piccolo server locale
    (127.0.0.1), così funziona anche senza Internet;
  - usa le credenziali Git del computer (Windows Credential Manager, libsecret
    su Debian, Keychain su macOS), le stesse di quando si clona un repository:
    nessuna password scritta dentro il programma o sul disco esterno;
  - controlla se su GitHub ci sono aggiornamenti e, se ci sono, lo dice e li applica;
  - verifica le impronte, ripara il danneggiato, racconta la cronologia e
    riporta il clone a un commit o a un'etichetta;
  - crea il libretto in PDF (impaginato qui, senza browser) e con --stampa lo
    manda alla stampante;
  - si installa come attività giornaliera di Windows per aggiornarsi da solo;
  - copia tutto su un'altra unità, per avere più supporti;
  - ha una finestra semplice (--gui) per chi preferisce i pulsanti ai comandi
    e una procedura guidata (--guida): riconosce i dispositivi collegati, chiede
    dove salvare e prepara la copia completa con il motore già incluso.

Uso:
    python3 portatile.py --guida                      # procedura guidata passo per passo
    python3 portatile.py --login                      # credenziali Git del computer
    python3 portatile.py --prepara --unita D:         # clone + GitHub offline
    python3 portatile.py --apri --unita D:            # apre il sito dal disco
    python3 portatile.py --aggiorna --unita D: [--applica]
    python3 portatile.py --verifica --unita D:
    python3 portatile.py --ripara --unita D:
    python3 portatile.py --stato --unita D:
    python3 portatile.py --cronologia --unita D: [--quanti 30]
    python3 portatile.py --ripristina v1.1.0 --unita D: [--forza]
    python3 portatile.py --github-offline --unita D: [--a CARTELLA]
    python3 portatile.py --libretto --unita D: [--stampa]
    python3 portatile.py --installa --unita D: [--ora 09:00]
    python3 portatile.py --disinstalla
    python3 portatile.py --copia --unita D: --a E:
    python3 portatile.py --specchio --unita D: [--senza-pacchetto]
    python3 portatile.py --sincronizza --unita D: [--senza-pacchetto]
    python3 portatile.py --gui [--unita D:]
    python3 portatile.py --versione

Se --unita non è indicata si usa la variabile SITO_PORTATILE, oppure la cartella
in cui si trova questo programma (utile quando si lancia dal disco stesso).

Solo libreria standard di Python. Autore: Danilo D'Auria - licenza MIT.
Il sito e i suoi contenuti restano CC BY-NC-SA 4.0 (vedi LICENZA-CONTENUTI.md).
"""
import getpass
import hashlib
import html
import http.server
import io
import os
import pathlib
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import webbrowser

VERSIONE = "1.3.1"

QUI = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(QUI)
SCRIPT = os.path.abspath(__file__)
REMOTO = "https://github.com/danilodauria/danilodauria.github.io.git"
NOME_SITO = "danilodauria.github.io"
NOME_ARCHIVI = "archivi"
NOME_LIBRETTO = "libretto-portatile.pdf"
NOME_AVVISO = "aggiornamenti.html"
COMPITO = "Sito portatile"
UNITA = os.environ.get("SITO_PORTATILE", "")
TENERE_ARCHIVI = 3

# specchio (mirror) del repository: copia nuda di Git, con verifica e pacchetto unico
CARTELLA_SPECCHIO = "backup-sito"
SPECCHIO = "sito.git"
TENERE_PACCHETTI = 3
SPAZIO_MINIMO = 300 * 1024 * 1024
SPAZIO_AGGIORNAMENTO = 120 * 1024 * 1024


# ---------------------------------------------------------------- utilita' di base
def git(*argomenti, cartella=None, cattura=False, ambiente=None):
    """Esegue git in una cartella. Le uscite passano da file, mai da pipe."""
    comando = ["git"] + list(argomenti)
    dove = cartella or REPO
    if not cattura:
        esito = subprocess.run(comando, cwd=dove, env=ambiente,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if esito.returncode != 0:
            raise RuntimeError("git %s non riuscito" % " ".join(argomenti))
        return ""
    with tempfile.TemporaryFile("w+", encoding="utf-8") as fuori, \
            tempfile.TemporaryFile("w+", encoding="utf-8") as dentro:
        esito = subprocess.run(comando, cwd=dove, env=ambiente, stdout=fuori, stderr=dentro)
        fuori.seek(0)
        dentro.seek(0)
        uscita = fuori.read()
        errore = dentro.read()
    if esito.returncode != 0:
        raise RuntimeError("git %s: %s" % (" ".join(argomenti), errore.strip()))
    return uscita.strip()


def normalizza(percorso):
    """«D:» da solo significa la radice dell'unità."""
    percorso = percorso.strip().strip('"')
    if re.fullmatch(r"[A-Za-z]:", percorso):
        percorso += os.sep
    return os.path.abspath(percorso)


def unita_pronta(percorso):
    if not os.path.isdir(percorso):
        return False
    prova = os.path.join(percorso, ".portatile-scrivibile")
    try:
        with open(prova, "w", encoding="utf-8") as file:
            file.write("prova")
        os.remove(prova)
    except OSError:
        return False
    return True


def impronta(percorso):
    calcolo = hashlib.sha256()
    with open(percorso, "rb") as file:
        for pezzo in iter(lambda: file.read(1048576), b""):
            calcolo.update(pezzo)
    return calcolo.hexdigest()


def decodifica(dati):
    """L'uscita dei programmi di Windows non è UTF-8: si prova nell'ordine giusto."""
    for codifica in (os.device_encoding(1), "utf-8", "cp850", "cp1252"):
        if not codifica:
            continue
        try:
            return dati.decode(codifica)
        except UnicodeDecodeError:
            continue
    return dati.decode("utf-8", errors="replace")


def comando_esterno(comando):
    esito = subprocess.run(comando, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    return esito.returncode, decodifica(esito.stdout or b"")


def cartella_lavoro(unita):
    """Dove sta il clone portatile, dentro l'unità."""
    return os.path.join(normalizza(unita), NOME_SITO)


def spazio_necessario(radice):
    """Spazio libero che serve: copia nuova oppure aggiornamento di una copia esistente."""
    return SPAZIO_AGGIORNAMENTO if os.path.isdir(cartella_lavoro(radice)) else SPAZIO_MINIMO


def controlla_unita(unita):
    if not unita:
        print("Indica l'unità esterna, per esempio: --unita D:")
        print("(oppure imposta SITO_PORTATILE). Con --aiuto l'elenco completo dei comandi.")
        return None
    radice = normalizza(unita)
    if not unita_pronta(radice):
        print("Unità non collegata o non scrivibile: %s" % radice)
        print("Collega il disco (Hdd, Ssd o pendrive) e riprova.")
        return None
    return radice




def unita_predefinita():
    """Se il programma gira da un disco già preparato, usa quel disco come unità."""
    if os.path.isfile(os.path.join(REPO, "index.html")) and os.path.isdir(os.path.join(REPO, ".git")):
        candidata = os.path.dirname(REPO)
        if os.path.isfile(os.path.join(candidata, "AVVIA-Windows.cmd")) and unita_pronta(candidata):
            return candidata
    return ""


def verifica_archivi(radice):
    """Controlla le impronte sha256 degli archivi presenti."""
    cartella = os.path.join(radice, NOME_ARCHIVI)
    problemi = []
    if not os.path.isdir(cartella):
        return problemi
    for nome in os.listdir(cartella):
        if not nome.endswith(".sha256"):
            continue
        percorso = os.path.join(cartella, nome)
        try:
            with open(percorso, encoding="utf-8") as file:
                riga = file.read().strip()
            attesa, nome_archivio = riga.split(None, 1)
            nome_archivio = nome_archivio.strip()
            percorso_archivio = os.path.join(cartella, nome_archivio)
            if not os.path.isfile(percorso_archivio):
                problemi.append("Archivio mancante: %s" % nome_archivio)
                continue
            if impronta(percorso_archivio) != attesa:
                problemi.append("Impronta non valida: %s" % nome_archivio)
        except (OSError, ValueError) as errore:
            problemi.append("File di impronta illeggibile %s: %s" % (nome, errore))
    return problemi


def verifica_pacchetti(radice):
    """Controlla le impronte sha256 dei pacchetti dello specchio."""
    cartella = os.path.join(radice, CARTELLA_SPECCHIO)
    problemi = []
    if not os.path.isdir(cartella):
        return problemi
    for nome in os.listdir(cartella):
        if not nome.endswith(".sha256"):
            continue
        percorso = os.path.join(cartella, nome)
        try:
            with open(percorso, encoding="utf-8") as file:
                riga = file.read().strip()
            attesa, nome_pacchetto = riga.split(None, 1)
            nome_pacchetto = nome_pacchetto.strip()
            percorso_pacchetto = os.path.join(cartella, nome_pacchetto)
            if not os.path.isfile(percorso_pacchetto):
                problemi.append("Pacchetto mancante: %s" % nome_pacchetto)
                continue
            if impronta(percorso_pacchetto) != attesa:
                problemi.append("Impronta non valida: %s" % nome_pacchetto)
        except (OSError, ValueError) as errore:
            problemi.append("File di impronta illeggibile %s: %s" % (nome, errore))
    return problemi


def verifica(unita):
    radice = controlla_unita(unita)
    if not radice:
        return 1
    clone = cartella_lavoro(radice)
    problemi = []
    print("Verifica del disco: %s" % radice)
    print("  Spazio libero: %.1f GB" % (shutil.disk_usage(radice).free / 1073741824.0))

    if not os.path.isdir(os.path.join(clone, ".git")):
        problemi.append("Clone assente o senza storia Git.")
    else:
        sano, dettaglio = controlla_integrita(clone)
        if not sano:
            problemi.append("Clone non integro: %s" % dettaglio)
        else:
            print("  Clone: integro (git fsck uscita 0)")
        stato = git("status", "--porcelain", cartella=clone, cattura=True)
        if stato:
            problemi.append("Clone con modifiche locali non committate.")
        else:
            print("  Clone: nessuna modifica locale")
        try:
            testa = git("rev-parse", "--short", "HEAD", cartella=clone, cattura=True)
            print("  Clone: commit %s" % testa)
        except RuntimeError as errore:
            problemi.append(str(errore))

    specchio = os.path.join(radice, CARTELLA_SPECCHIO, SPECCHIO)
    if os.path.isdir(specchio):
        sano, dettaglio = controlla_integrita(specchio)
        if not sano:
            problemi.append("Specchio non integro: %s" % dettaglio)
        else:
            print("  Specchio: integro (git fsck uscita 0)")
    else:
        print("  Specchio: non presente")

    problemi += verifica_archivi(radice)
    problemi += verifica_pacchetti(radice)
    for nome in ("AVVIA-Windows.cmd", "avvia-mac.command", "avvia-linux.sh", NOME_LIBRETTO, "libretto-portatile.html"):
        if not os.path.isfile(os.path.join(radice, nome)):
            problemi.append("File mancante: %s" % nome)
    motore = os.path.join(radice, "strumenti", "portatile.py")
    if not (os.path.isfile(motore)
            or os.path.isfile(os.path.join(radice, "strumenti", "portatile.exe"))):
        problemi.append("Motore mancante: strumenti/portatile.py")
    elif not os.path.isfile(os.path.join(radice, "strumenti", "guida.py")):
        problemi.append("Modulo mancante: strumenti/guida.py")
    if problemi:
        print("")
        print("Verifica NON superata: %d problemi." % len(problemi))
        for voce in problemi:
            print("  - " + voce)
        print("Usa --ripara per tentare il ripristino.")
        return 1
    print("")
    print("Verifica superata: clone, specchio, archivi, pacchetti e lanciatori a posto.")
    return 0


def ripara(unita):
    radice = controlla_unita(unita)
    if not radice:
        return 1
    clone = cartella_lavoro(radice)
    specchio = os.path.join(radice, CARTELLA_SPECCHIO, SPECCHIO)

    if os.path.isdir(clone):
        sano = True
        if os.path.isdir(os.path.join(clone, ".git")):
            sano, _ = controlla_integrita(clone)
        if not sano:
            print("Clone danneggiato: lo ricreo.")
            backup = clone + ".danneggiato-" + time.strftime("%Y%m%d-%H%M%S")
            try:
                os.rename(clone, backup)
            except OSError:
                shutil.rmtree(clone, ignore_errors=True)
    if not os.path.isdir(os.path.join(clone, ".git")):
        print("Clono il repository sull'unita'...")
        git("clone", REMOTO, clone, cattura=True)

    if os.path.isdir(specchio):
        sano, _ = controlla_integrita(specchio)
        if not sano:
            print("Specchio danneggiato: lo ricreo.")
            shutil.rmtree(os.path.join(radice, CARTELLA_SPECCHIO), ignore_errors=True)
    if not os.path.isdir(specchio):
        os.makedirs(os.path.join(radice, CARTELLA_SPECCHIO), exist_ok=True)
        prepara_specchio(specchio)

    print("Rigenero archivio, lanciatori, motore e libretto...")
    crea_archivio(clone, radice)
    scrivi_lanciatori(radice)
    copia_motore(radice)
    libretto(radice, silenzioso=True)
    esegui_specchio(radice, con_pacchetto=True, silenzioso=True)
    print("Riparazione finita. Esegui --verifica per confermare.")
    return 0

# ---------------------------------------------------------------- credenziali Git
HOST_GIT = "github.com"


def ambiente_git(interattivo=False):
    """L'ambiente per git: nelle esecuzioni automatiche non deve mai chiedere nulla.

    Le credenziali non passano da qui: le prende git dal gestore del sistema
    (Windows Credential Manager, libsecret, Keychain). Il programma non le legge
    e non le scrive mai su disco.
    """
    ambiente = dict(os.environ)
    if not interattivo:
        ambiente["GIT_TERMINAL_PROMPT"] = "0"
        ambiente["GCM_INTERACTIVE"] = "never"
    return ambiente


def credenziali_presenti(host=HOST_GIT):
    """Le credenziali per l'host sono già nel gestore del sistema? (senza mostrarle)"""
    richiesta = "protocol=https\nhost=%s\n\n" % host
    esito = subprocess.run(["git", "credential", "fill"], input=richiesta, text=True,
                           stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                           env=ambiente_git(interattivo=False))
    if esito.returncode != 0 or not esito.stdout:
        return None
    dati = {}
    for riga in esito.stdout.splitlines():
        if "=" in riga:
            chiave, valore = riga.split("=", 1)
            dati[chiave] = valore
    return dati or None


def salva_credenziali(utente, parola, host=HOST_GIT):
    """Consegna utente e parola al gestore del sistema, che le cifra lui."""
    corpo = ("protocol=https\nhost=%s\nusername=%s\npassword=%s\n\n"
             % (host, utente, parola))
    esito = subprocess.run(["git", "credential", "approve"], input=corpo, text=True,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           env=ambiente_git(interattivo=False))
    return esito.returncode == 0


def cancella_credenziali(host=HOST_GIT):
    """Toglie le credenziali dal gestore del sistema (non dal repository)."""
    dati = credenziali_presenti(host) or {}
    corpo = "protocol=https\nhost=%s\n" % host
    if dati.get("username"):
        corpo += "username=%s\n" % dati["username"]
    corpo += "\n"
    esito = subprocess.run(["git", "credential", "reject"], input=corpo, text=True,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           env=ambiente_git(interattivo=False))
    return esito.returncode == 0


def gestore_credenziali():
    """Quale gestore usa questo computer (solo per dirlo all'utente)."""
    try:
        valore = git("config", "--get", "credential.helper", cattura=True,
                     ambiente=ambiente_git(False))
    except RuntimeError:
        valore = ""
    if os.name == "nt":
        return valore or "manager (Windows Credential Manager)"
    if sys.platform == "darwin":
        return valore or "osxkeychain (Keychain)"
    return valore or "libsecret / store (impostare git config credential.helper)"


def login(host=HOST_GIT):
    """Controlla le credenziali Git; se mancano le chiede una volta e le affida al sistema."""
    print("Credenziali Git per %s" % host)
    print("  Gestore: %s" % gestore_credenziali())
    dati = credenziali_presenti(host)
    if dati and dati.get("username"):
        print("  Già presenti per l'utente «%s» (la parola non viene mai mostrata)." % dati["username"])
        print("  Per cambiarle: --logout e poi --login.")
        return 0
    print("  Non ci sono credenziali salvate per questo computer.")
    print("  Servono solo per i repository privati: quelle pubbliche si clonano senza.")
    try:
        utente = input("  Utente GitHub: ").strip()
        parola = getpass.getpass("  Parola o token (non viene mostrata): ")
    except (EOFError, KeyboardInterrupt):
        print("")
        print("  Annullato: non ho salvato niente.")
        return 1
    if not utente or not parola:
        print("  Utente o parola vuoti: non ho salvato niente.")
        return 1
    if not salva_credenziali(utente, parola, host):
        print("  Il gestore del sistema ha rifiutato il salvataggio.")
        print("  Su Debian: sudo apt install libsecret-1-0 e git config --global credential.helper libsecret")
        return 1
    print("  Fatto: le credenziali sono nel gestore del computer, non nel programma.")
    print("  Da adesso git le usa da solo, come quando si clona dal terminale.")
    return 0


def logout(host=HOST_GIT):
    if cancella_credenziali(host):
        print("Credenziali per %s rimosse dal gestore del computer." % host)
        return 0
    print("Non sono riuscito a rimuoverle: aprine la voce nel gestore del sistema.")
    return 1


# ---------------------------------------------------------------- cronologia, stato, ripristino
def cronologia(unita, quanti=20):
    radice = controlla_unita(unita)
    if not radice:
        return 1
    clone = cartella_lavoro(radice)
    specchio = os.path.join(radice, CARTELLA_SPECCHIO, SPECCHIO)
    dove = specchio if os.path.isdir(specchio) else clone
    if not os.path.isdir(os.path.join(dove, "objects")) and not os.path.isdir(os.path.join(dove, ".git")):
        print("Non trovo né il clone né lo specchio in %s: lancia prima --prepara." % radice)
        return 1
    print("Cronologia del repository su %s" % radice)
    righe = git("log", "--date=short", "--pretty=format:%h  %ad  %s",
                "-n", str(quanti), "--all", cartella=dove, cattura=True).splitlines()
    for riga in righe:
        print("  " + riga)
    etichette = git("tag", "--sort=-creatordate", cartella=dove, cattura=True).splitlines()
    if etichette:
        print("")
        print("Etichette (versioni): %s" % ", ".join(etichette[:12]))
    print("")
    print("Per tornare a una versione: --ripristina NOME --unita \"%s\"" % unita)
    return 0


def ripristina(unita, riferimento, forza=False):
    radice = controlla_unita(unita)
    if not radice:
        return 1
    clone = cartella_lavoro(radice)
    if not os.path.isdir(os.path.join(clone, ".git")):
        print("Non trovo il clone in %s: lancia prima --prepara." % clone)
        return 1
    if not riferimento:
        print("Indica il commit o l'etichetta: --ripristina v1.1.0 --unita D:")
        return 1
    try:
        commit = git("rev-parse", "--verify", riferimento + "^{commit}",
                     cartella=clone, cattura=True)
    except RuntimeError:
        print("Non esiste «%s» in questo repository. Guarda --cronologia." % riferimento)
        return 1
    modifiche = git("status", "--porcelain", cartella=clone, cattura=True)
    if modifiche and not forza:
        print("Il clone ha modifiche locali: non lo tocco.")
        print("Salvale con git, oppure rilancia con --forza per buttarle via.")
        return 1
    if modifiche:
        git("reset", "--hard", cartella=clone)
    git("checkout", "--detach", commit, cartella=clone, cattura=True)
    print("Clone riportato a %s (%s)." % (riferimento, commit[:9]))
    print("Il sito sul disco è ora quello di quella versione; --aggiorna --applica lo riporta a main.")
    return 0


def stato_attivita():
    if os.name != "nt":
        print("Attività pianificata: solo Windows (su Linux usare cron).")
        return 0
    uscita, testo = comando_esterno(["schtasks", "/Query", "/TN", COMPITO, "/FO", "LIST"])
    if uscita == 0:
        print("Attività pianificata: installata.")
        for riga in testo.splitlines():
            if riga.strip().startswith(("Prossima esecuzione", "Next Run", "Ultima esecuzione",
                                        "Last Run", "Stato", "Status")):
                print("  " + riga.strip())
    else:
        print("Attività pianificata: non installata (--installa --unita D:).")
    return 0


def stato(unita=""):
    """Fotografia del disco: cosa c'è, quanto è aggiornato, cosa manca."""
    print("Portatile %s" % VERSIONE)
    print("  Python: %s" % sys.version.split()[0])
    dati = credenziali_presenti()
    print("  Credenziali Git: %s" % ("presenti per «%s»" % dati["username"]
                                    if dati and dati.get("username") else "non salvate (--login)"))
    if not unita:
        print("  Unità: non indicata (--unita D:)")
        return 0
    radice = normalizza(unita)
    if not os.path.isdir(radice):
        print("  Unità: %s non collegata" % radice)
        return 1
    print("  Unità: %s" % radice)
    try:
        uso = shutil.disk_usage(radice)
        print("  Spazio: %.1f GB liberi su %.1f GB" % (uso.free / 1073741824.0,
                                                      uso.total / 1073741824.0))
    except OSError:
        pass
    clone = cartella_lavoro(radice)
    if os.path.isdir(os.path.join(clone, ".git")):
        testa = git("rev-parse", "--short", "HEAD", cartella=clone, cattura=True)
        ramo = git("rev-parse", "--abbrev-ref", "HEAD", cartella=clone, cattura=True)
        quando = git("log", "-1", "--date=short", "--pretty=format:%ad",
                     cartella=clone, cattura=True)
        print("  Clone: ramo %s, commit %s del %s" % (ramo, testa, quando))
        sporco = git("status", "--porcelain", cartella=clone, cattura=True)
        print("  Clone: %s" % ("modifiche locali da decidere" if sporco else "nessuna modifica locale"))
    else:
        print("  Clone: assente")
    specchio = os.path.join(radice, CARTELLA_SPECCHIO, SPECCHIO)
    if os.path.isdir(specchio):
        rami = git("for-each-ref", "--count=1000", "refs/heads", "refs/tags",
                   cartella=specchio, cattura=True).splitlines()
        print("  GitHub offline: %s (%d rami/etichette)" % (specchio, len(rami)))
    else:
        print("  GitHub offline: assente")
    cartella = os.path.join(radice, NOME_ARCHIVI)
    if os.path.isdir(cartella):
        archivi = sorted(n for n in os.listdir(cartella) if n.endswith(".zip"))
        print("  Archivi: %d (ultimo %s)" % (len(archivi), archivi[-1] if archivi else "nessuno"))
    for nome in (NOME_LIBRETTO, "libretto-portatile.html", "AVVIA-Windows.cmd"):
        print("  %s: %s" % (nome, "presente" if os.path.isfile(os.path.join(radice, nome)) else "MANCANTE"))
    stato_attivita()
    return 0


def github_offline(unita, destinazione="", ramo="main"):
    """Clona dal disco, senza Internet: è il «GitHub offline» del supporto esterno."""
    radice = controlla_unita(unita)
    if not radice:
        return 1
    specchio = os.path.join(radice, CARTELLA_SPECCHIO, SPECCHIO)
    if not os.path.isdir(specchio):
        print("Non c'è ancora il GitHub offline in %s." % os.path.join(radice, CARTELLA_SPECCHIO))
        print("Lancialo con: --prepara (oppure --specchio) --unita \"%s\"" % unita)
        return 1
    arrivo = normalizza(destinazione) if destinazione else os.path.join(radice, "github-offline")
    if os.path.isdir(arrivo) and os.listdir(arrivo):
        print("La cartella di arrivo non è vuota: %s" % arrivo)
        return 1
    indirizzo = pathlib.Path(specchio).as_uri()
    print("Clono dal disco (nessuna rete): %s" % indirizzo)
    git("clone", "--branch", ramo, indirizzo, arrivo, cattura=True)
    print("")
    print("GitHub offline pronto: %s" % arrivo)
    print("  Da qui si lavora anche senza Internet: git log, git checkout, git tag.")
    print("  Per riportare i cambiamenti online serve un push verso GitHub, con le credenziali")
    print("  del computer (%s)." % ("Windows Credential Manager" if os.name == "nt" else
                                   "libsecret/Keychain"))
    return 0


# ---------------------------------------------------------------- finestra grafica
def gui(unita=""):
    """Una finestra sola, con i pulsanti delle cose che si fanno davvero."""
    try:
        import contextlib
        import tkinter as tk
        from tkinter import filedialog, messagebox, scrolledtext
    except Exception as errore:                                  # niente schermo, niente tkinter
        print("La finestra grafica non è disponibile (%s)." % errore)
        print("Si può fare tutto da terminale: --aiuto elenca i comandi.")
        return 1

    class Finestra(tk.Tk):
        def __init__(self):
            super().__init__()
            self.title("Portatile %s" % VERSIONE)
            self.geometry("820x620")
            self.configure(bg="#fbf6ee")
            self.unita = tk.StringVar(value=unita)
            self.occupato = False

            testa = tk.Frame(self, bg="#14232e", padx=16, pady=12)
            testa.pack(fill="x")
            tk.Label(testa, text="Portatile", bg="#14232e", fg="#ffffff",
                     font=("Segoe UI", 16, "bold")).pack(anchor="w")
            tk.Label(testa, text="Il tuo GitHub offline, su un supporto esterno",
                     bg="#14232e", fg="#d8e2ea", font=("Segoe UI", 10)).pack(anchor="w")

            riga = tk.Frame(self, padx=12, pady=10)
            riga.pack(fill="x")
            tk.Label(riga, text="Unità o cartella:").pack(side="left")
            tk.Entry(riga, textvariable=self.unita, width=42).pack(side="left", padx=6)
            tk.Button(riga, text="Scegli…", command=self.scegli).pack(side="left")

            pulsanti = tk.Frame(self, padx=12)
            pulsanti.pack(fill="x")
            carica = _carica_guida()
            voci = [
                ("Procedura guidata", lambda: carica.wizard_gui(self.unita.get(), parent=self)),
                ("Prepara", lambda: prepara(self.unita.get())),
                ("Apri il sito", lambda: apri(self.unita.get())),
                ("Aggiorna", lambda: sincronizza(self.unita.get(), silenzioso=True)),
                ("Verifica", lambda: verifica(self.unita.get())),
                ("Ripara", lambda: ripara(self.unita.get())),
                ("Stato", lambda: stato(self.unita.get())),
                ("Cronologia", lambda: cronologia(self.unita.get())),
                ("Libretto", self.libretto),
                ("GitHub offline", lambda: github_offline(self.unita.get())),
                ("Credenziali", login),
            ]
            for indice, (etichetta, azione) in enumerate(voci):
                tk.Button(pulsanti, text=etichetta, width=14, command=azione).grid(
                    row=indice // 4, column=indice % 4, padx=4, pady=4, sticky="ew")
            for colonna in range(4):
                pulsanti.columnconfigure(colonna, weight=1)

            self.registro = scrolledtext.ScrolledText(self, height=22, bg="#1c2730", fg="#ecf1f4",
                                                     insertbackground="#ecf1f4",
                                                     font=("Consolas", 9))
            self.registro.pack(fill="both", expand=True, padx=12, pady=12)
            self.scrivi("Pronto. Scegli l'unità e premi «Prepara» la prima volta.")

        def scegli(self):
            cartella = filedialog.askdirectory(title="Scegli l'unità o la cartella")
            if cartella:
                self.unita.set(cartella)

        def scrivi(self, testo):
            self.registro.insert("end", testo + "\n")
            self.registro.see("end")

        def libretto(self):
            radice = controlla_unita(self.unita.get())
            if radice:
                libretto(radice)

        def esegui(self, azione):
            if self.occupato:
                return
            self.occupato = True
            buffer = io.StringIO()

            def lavoro():
                try:
                    with contextlib.redirect_stdout(buffer), contextlib.redirect_stderr(buffer):
                        azione()
                except SystemExit:
                    pass
                except Exception:
                    buffer.write("Errore: " + traceback.format_exc(limit=2))
                finally:
                    self.occupato = False
                    testo = buffer.getvalue()
                    self.after(0, lambda: self.scrivi(testo.rstrip() or "(nessuna uscita)"))

            threading.Thread(target=lavoro, daemon=True).start()

    finestra = Finestra()
    # ogni pulsante passa da esegui, così la finestra non si blocca
    for figlio in finestra.winfo_children():
        if isinstance(figlio, tk.Frame):
            for nipote in figlio.winfo_children():
                if isinstance(nipote, tk.Button) and nipote.cget("text") not in (
                        "Scegli…", "Procedura guidata"):
                    comando = nipote.cget("command")
                    nipote.configure(command=lambda c=comando: finestra.esegui(c))
    finestra.mainloop()
    return 0


# ---------------------------------------------------------------- guida esterna
def _carica_guida():
    """Carica il modulo della procedura guidata (guida.py) e gli passa questo programma."""
    import guida
    guida.P = sys.modules[__name__]
    return guida


# ---------------------------------------------------------------- preparazione
LANCIATORE_WIN = """@echo off
rem Autore: Danilo D'Auria - licenza MIT. Apre il sito portatile dal disco.
set DOVE=%~dp0
if exist "%DOVE%strumenti\\portatile.py" (
  where py >nul 2>nul && (py "%DOVE%strumenti\\portatile.py" --apri --unita "%DOVE%" & goto :eof)
  where python >nul 2>nul && (python "%DOVE%strumenti\\portatile.py" --apri --unita "%DOVE%" & goto :eof)
  where python3 >nul 2>nul && (python3 "%DOVE%strumenti\\portatile.py" --apri --unita "%DOVE%" & goto :eof)
)
if exist "%DOVE%strumenti\\portatile.exe" (
  "%DOVE%strumenti\\portatile.exe" --apri --unita "%DOVE%"
  goto :eof
)
if exist "%DOVE%%SITO%\\strumenti\\portatile.py" (
  where py >nul 2>nul && (py "%DOVE%%SITO%\\strumenti\\portatile.py" --apri --unita "%DOVE%" & goto :eof)
  where python >nul 2>nul && (python "%DOVE%%SITO%\\strumenti\\portatile.py" --apri --unita "%DOVE%" & goto :eof)
  where python3 >nul 2>nul && (python3 "%DOVE%%SITO%\\strumenti\\portatile.py" --apri --unita "%DOVE%" & goto :eof)
)
echo Python non risulta installato: apro la pagina iniziale direttamente dal disco.
start "" "%DOVE%%SITO%\\index.html"
"""

LANCIATORE_SH = """#!/bin/sh
# Autore: Danilo D'Auria - licenza MIT. Apre il sito portatile dal disco.
DOVE=$(cd "$(dirname "$0")" && pwd)
MOTORE="$DOVE/strumenti/portatile.py"
[ -f "$MOTORE" ] || MOTORE="$DOVE/%s/strumenti/portatile.py"
if command -v python3 >/dev/null 2>&1 && [ -f "$MOTORE" ]; then
  exec python3 "$MOTORE" --apri --unita "$DOVE"
fi
if command -v xdg-open >/dev/null 2>&1; then
  xdg-open "$DOVE/%s/index.html" >/dev/null 2>&1 && exit 0
fi
echo "Installa Python 3 (sudo apt install python3) e rilancia $0."
"""


def copia_motore(radice):
    """Mette il motore (questo programma) sul disco: la copia si apre anche su un altro PC."""
    cartella = os.path.join(radice, "strumenti")
    os.makedirs(cartella, exist_ok=True)
    if getattr(sys, "frozen", False):
        destinazione = os.path.join(cartella, os.path.basename(sys.executable))
        sorgente = sys.executable
        if os.path.abspath(sorgente) != os.path.abspath(destinazione):
            shutil.copy2(sorgente, destinazione)
        return destinazione
    destinazione = os.path.join(cartella, "portatile.py")
    if os.path.abspath(SCRIPT) != os.path.abspath(destinazione):
        shutil.copy2(SCRIPT, destinazione)
    guida_qui = os.path.join(QUI, "guida.py")
    if os.path.isfile(guida_qui):
        shutil.copy2(guida_qui, os.path.join(cartella, "guida.py"))
    return destinazione


def scrivi_lanciatori(radice):
    percorso = os.path.join(radice, "AVVIA-Windows.cmd")
    with open(percorso, "w", encoding="utf-8", newline="\r\n") as file:
        file.write(LANCIATORE_WIN.replace("%SITO%", NOME_SITO))
    scritti = [percorso]
    for nome in ("avvia-mac.command", "avvia-linux.sh"):
        percorso = os.path.join(radice, nome)
        with open(percorso, "w", encoding="utf-8", newline="\n") as file:
            file.write(LANCIATORE_SH % (NOME_SITO, NOME_SITO))
        try:
            os.chmod(percorso, 0o755)
        except OSError:
            pass
        scritti.append(percorso)
    return scritti


def crea_archivio(clone, radice):
    """Uno zip del sito così com'è nel clone, senza la storia di Git."""
    cartella = os.path.join(radice, NOME_ARCHIVI)
    os.makedirs(cartella, exist_ok=True)
    nome = "sito-%s.zip" % time.strftime("%Y-%m-%d")
    percorso = os.path.join(cartella, nome)
    git("archive", "--format=zip", "-o", percorso, "HEAD", cartella=clone)
    with open(percorso + ".sha256", "w", encoding="utf-8", newline="\n") as file:
        file.write("%s  %s\n" % (impronta(percorso), nome))
    vecchi = sorted(n for n in os.listdir(cartella) if n.startswith("sito-") and n.endswith(".zip"))
    for nome_vecchio in (vecchi[:-TENERE_ARCHIVI] if len(vecchi) > TENERE_ARCHIVI else []):
        for fine in ("", ".sha256"):
            percorso_vecchio = os.path.join(cartella, nome_vecchio + fine)
            if os.path.isfile(percorso_vecchio):
                os.remove(percorso_vecchio)
    return percorso


def prepara(unita, con_specchio=True):
    radice = controlla_unita(unita)
    if not radice:
        return 1
    libero = shutil.disk_usage(radice).free
    necessario = spazio_necessario(radice)
    if libero < necessario:
        print("Spazio insufficiente su %s: %.0f MB liberi, servono almeno %.0f MB."
              % (radice, libero / 1048576.0, necessario / 1048576.0))
        return 1
    clone = cartella_lavoro(radice)
    if os.path.isdir(os.path.join(clone, ".git")):
        print("Clone già presente: lo aggiorno.")
        git("remote", "set-url", "origin", REMOTO, cartella=clone)
        git("fetch", "--prune", "origin", cartella=clone, cattura=True)
        git("merge", "--ff-only", "origin/main", cartella=clone)
    else:
        print("Copio il repository sull'unità (una volta sola, circa 60 MB)...")
        git("clone", REMOTO, clone, cattura=True)

    testa = git("rev-parse", "--short", "HEAD", cartella=clone, cattura=True)
    ramo = git("rev-parse", "--abbrev-ref", "HEAD", cartella=clone, cattura=True)
    archivio = crea_archivio(clone, radice)
    lanciatori = scrivi_lanciatori(radice)
    motore = copia_motore(radice)

    print("Sito portatile pronto in: %s" % radice)
    print("  Clone:      %s (ramo %s, commit %s)" % (clone, ramo, testa))
    print("  Archivio:   %s (%.1f MB, sha256 %s)"
          % (archivio, os.path.getsize(archivio) / 1048576.0, impronta(archivio)[:16] + "…"))
    print("  Lanciatori: %s" % ", ".join(os.path.basename(x) for x in lanciatori))
    print("  Motore:     %s" % motore)
    if libretto(radice, silenzioso=True) == 0:
        print("  Libretto:   %s" % os.path.join(radice, NOME_LIBRETTO))
    if con_specchio:
        print("")
        print("Preparo il GitHub offline (specchio completo + pacchetto)...")
        if esegui_specchio(radice, con_pacchetto=True, silenzioso=False) != 0:
            print("Il GitHub offline non è verificato: guarda le righe qui sopra.")
    print("")
    print("Per aprire il sito da questo disco: --apri --unita \"%s\"" % unita)
    print("Per clonarlo senza Internet: --github-offline --unita \"%s\"" % unita)
    return 0


# ---------------------------------------------------------------- specchio (mirror) del repository
def prepara_specchio(percorso):
    """Crea lo specchio la prima volta, altrimenti lo aggiorna (rami, etichette, prune)."""
    if not os.path.isdir(percorso):
        git("clone", "--mirror", REMOTO, percorso, cattura=True)
        return "creato"
    git("remote", "update", "--prune", cartella=percorso, cattura=True)
    return "aggiornato"


def riferimenti_locali(percorso):
    """Rami ed etichette dello specchio: nome -> commit."""
    elenco = git("for-each-ref", "--format=%(refname) %(objectname)",
                 "refs/heads", "refs/tags", cartella=percorso, cattura=True)
    fuori = {}
    for riga in elenco.splitlines():
        if not riga.strip():
            continue
        nome, impronta_commit = riga.split()
        fuori[nome] = impronta_commit
    return fuori


def riferimenti_remoti(percorso):
    """Rami ed etichette su GitHub, letti adesso, non dal disco."""
    elenco = git("ls-remote", "--heads", "--tags", "origin",
                 cartella=percorso, cattura=True)
    fuori = {}
    for riga in elenco.splitlines():
        if not riga.strip():
            continue
        impronta_commit, nome = riga.split()
        if nome.endswith("^{}"):
            continue          # etichetta annotata: vale il commit, non l'oggetto tag
        fuori[nome] = impronta_commit
    return fuori


def confronta_riferimenti(locali, remoti):
    """Differenze fra specchio e GitHub, in italiano."""
    problemi = []
    for nome in sorted(set(remoti) - set(locali)):
        problemi.append("%s: c'e' su GitHub e non nello specchio." % nome)
    for nome in sorted(set(locali) - set(remoti)):
        problemi.append("%s: c'e' nello specchio e non su GitHub." % nome)
    for nome in sorted(set(locali) & set(remoti)):
        if locali[nome] != remoti[nome]:
            problemi.append("%s: specchio %s, GitHub %s."
                            % (nome, locali[nome][:9], remoti[nome][:9]))
    return problemi


def controlla_integrita(percorso):
    """git fsck leggero: verifica che ogni oggetto raggiungibile ci sia davvero."""
    try:
        git("fsck", "--connectivity-only", "--no-progress",
            cartella=percorso, cattura=True)
    except RuntimeError as errore:
        return False, str(errore)
    return True, ""


def crea_pacchetto_specchio(percorso, cartella):
    """Un file unico con tutta la storia dello specchio, verificato e con la sua impronta."""
    nome = "sito-%s.bundle" % time.strftime("%Y-%m-%d")
    pacchetto = os.path.join(cartella, nome)
    git("bundle", "create", pacchetto, "--all", cartella=percorso)
    git("bundle", "verify", pacchetto, cartella=percorso, cattura=True)
    firma = impronta(pacchetto)
    with open(pacchetto + ".sha256", "w", encoding="utf-8", newline="\n") as file:
        file.write("%s  %s\n" % (firma, nome))
    return pacchetto, firma


def ruota_pacchetti(cartella):
    """Tiene i pacchetti piu' recenti e cancella i piu' vecchi."""
    pacchetti = sorted(n for n in os.listdir(cartella) if n.startswith("sito-") and n.endswith(".bundle"))
    tolte = 0
    for nome in (pacchetti[:-TENERE_PACCHETTI] if len(pacchetti) > TENERE_PACCHETTI else []):
        for fine in ("", ".sha256"):
            percorso = os.path.join(cartella, nome + fine)
            if os.path.isfile(percorso):
                os.remove(percorso)
        tolte += 1
    return tolte


def esegui_specchio(unita, con_pacchetto=True, silenzioso=False):
    """Aggiorna il mirror, confronta, controlla integrita', salva il pacchetto. Torna 0 o 1."""
    radice = controlla_unita(unita)
    if not radice:
        return 1
    cartella = os.path.join(radice, CARTELLA_SPECCHIO)
    percorso = os.path.join(cartella, SPECCHIO)
    os.makedirs(cartella, exist_ok=True)

    esito = prepara_specchio(percorso)
    locali = riferimenti_locali(percorso)
    remoti = riferimenti_remoti(percorso)
    problemi = confronta_riferimenti(locali, remoti)
    if problemi:
        git("remote", "update", "--prune", cartella=percorso, cattura=True)
        locali = riferimenti_locali(percorso)
        remoti = riferimenti_remoti(percorso)
        problemi = confronta_riferimenti(locali, remoti)

    sano, dettaglio = controlla_integrita(percorso)
    testa = locali.get("refs/heads/main", "")
    if not silenzioso:
        print("Specchio: %s (%s)" % (percorso, esito))
        print("  Riferimenti: %d rami/etichette; main %s"
              % (len(locali), testa[:9] if testa else "assente"))
        if problemi:
            for voce in problemi:
                print("  - " + voce)
            print("  Riferimenti NON allineati a GitHub: %d differenze." % len(problemi))
        else:
            print("  Riferimenti allineati a GitHub: %d su %d." % (len(locali), len(remoti)))
        print("  Integrita': %s" % ("nessun oggetto mancante (fsck uscita 0)" if sano
                                    else "PROBLEMA - %s" % dettaglio))

    if con_pacchetto:
        pacchetto, firma = crea_pacchetto_specchio(percorso, cartella)
        tolte = ruota_pacchetti(cartella)
        if not silenzioso:
            print("  Pacchetto: %s (%.1f MB)"
                  % (pacchetto, os.path.getsize(pacchetto) / 1048576.0))
            print("    sha256 %s" % firma)
            if tolte:
                print("    Pacchetti vecchi rimossi: %d (restano i %d piu' recenti)." % (tolte, TENERE_PACCHETTI))

    if problemi or not sano:
        if not silenzioso:
            print("")
            print("Backup NON verificato: sistemare le voci segnate sopra prima di fidarsene.")
        return 1
    if not silenzioso:
        print("")
        print("Backup verificato: riferimenti, integrita'%s a posto."
              % (" e impronta" if con_pacchetto else ""))
    return 0


# ---------------------------------------------------------------- sincronizzazione completa
def sincronizza(unita, con_pacchetto=True, silenzioso=False, applica=True):
    """Aggiorna specchio, clone e archivi in un solo passo (compito giornaliero)."""
    if not silenzioso:
        print("=== Specchio (mirror + pacchetto) ===")
    esito_specchio = esegui_specchio(unita, con_pacchetto=con_pacchetto, silenzioso=silenzioso)
    if not silenzioso:
        print("")
        print("=== Clone sul disco ===")
    esito_clone = aggiorna(unita, applica=applica, silenzioso=silenzioso)
    if not silenzioso:
        print("")
        print("=== Libretto ===")
    libretto(controlla_unita(unita), silenzioso=True)
    if not silenzioso:
        print("Sincronizzazione finita.")
    return 0 if (esito_specchio == 0 and esito_clone == 0) else 1


# ---------------------------------------------------------------- apertura del sito
def porta_libera(preferita=8765):
    for porta in [preferita] + list(range(preferita + 1, preferita + 40)):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as prova:
            try:
                prova.bind(("127.0.0.1", porta))
            except OSError:
                continue
            return porta
    raise RuntimeError("nessuna porta libera fra %d e %d" % (preferita, preferita + 39))


def apri(unita, aprire_browser=True):
    clone = cartella_lavoro(unita) if unita else REPO
    if not os.path.isfile(os.path.join(clone, "index.html")):
        print("Non trovo il sito in %s: lancia prima --prepara --unita ..." % clone)
        return 1
    porta = porta_libera()
    gestore = lambda *a, **k: http.server.SimpleHTTPRequestHandler(*a, directory=clone, **k)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", porta), gestore)
    indirizzo = "http://127.0.0.1:%d/" % porta
    commit = ""
    if os.path.isdir(os.path.join(clone, ".git")):
        commit = git("rev-parse", "--short", "HEAD", cartella=clone, cattura=True)

    print("Sito portatile in funzione: %s" % indirizzo)
    print("  File: %s" % os.path.join(clone, "index.html"))
    if commit:
        print("  File: %s" % commit)
    print("  Il server ascolta solo su questo computer. Per chiudere: Ctrl+C.")
    if aprire_browser:
        threading.Thread(target=lambda: (time.sleep(0.6), webbrowser.open(indirizzo)),
                         daemon=True).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nChiuso.")
    finally:
        server.server_close()
    return 0


# ---------------------------------------------------------------- aggiornamenti
def pagina_avviso(clone, elenco, applicati):
    eseguiti = "\n".join("<li><code>%s</code></li>" % html.escape(riga) for riga in elenco)
    stato = ("Aggiornamenti applicati: il sito sul disco è ora all'ultima versione."
             if applicati else
             "Aggiornamenti disponibili: rilancia con <code>--aggiorna --applica</code> per applicarli.")
    return """<!doctype html><html lang="it"><head><meta charset="utf-8">
<title>Aggiornamenti del sito</title>
<style>body{font-family:system-ui,Segoe UI,sans-serif;max-width:42rem;margin:3rem auto;padding:0 1rem;
line-height:1.6;color:#1d2733}h1{font-size:1.6rem}code{background:#eef1f4;padding:.1rem .3rem;border-radius:.2rem}
ul{padding-left:1.2rem}footer{margin-top:2rem;color:#5b6773;font-size:.85rem}</style></head><body>
<h1>Ci sono novità su danilodauria.github.io</h1>
<p>%(stato)s</p><ul>%(elenco)s</ul>
<footer>Controllo del %(quando)s · disco: %(dove)s</footer></body></html>""" % {
        "stato": stato, "elenco": eseguiti,
        "quando": time.strftime("%d/%m/%Y %H:%M"),
        "dove": html.escape(clone)}


def aggiorna(unita, applica=False, silenzioso=False):
    clone = cartella_lavoro(unita) if unita else REPO
    if not os.path.isdir(os.path.join(clone, ".git")):
        if not silenzioso:
            print("Non trovo il clone in %s: lancia prima --prepara --unita ..." % clone)
        return 1
    git("remote", "set-url", "origin", REMOTO, cartella=clone)
    git("fetch", "--prune", "origin", cartella=clone, cattura=True)
    indietro = int(git("rev-list", "--count", "HEAD..origin/main", cartella=clone, cattura=True) or "0")
    avanti = int(git("rev-list", "--count", "origin/main..HEAD", cartella=clone, cattura=True) or "0")

    if indietro == 0:
        if not silenzioso:
            print("Nessun aggiornamento: il sito sul disco è già all'ultima versione di GitHub.")
        return 0

    elenco = git("log", "--oneline", "--no-decorate", "HEAD..origin/main",
                 cartella=clone, cattura=True).splitlines()
    if not silenzioso:
        print("Ci sono %d aggiornamenti su GitHub:" % indietro)
        for riga in elenco:
            print("  " + riga)

    applicati = False
    if applica and avanti == 0:
        git("merge", "--ff-only", "origin/main", cartella=clone)
        applicati = True
        if not silenzioso:
            print("Aggiornamenti applicati: ora il clone è a %s."
                  % git("rev-parse", "--short", "HEAD", cartella=clone, cattura=True))
    elif applica and avanti:
        print("Il clone ha modifiche locali: non lo aggiorno da solo. Usa git pull a mano.")
        return 1

    pagina = os.path.join(clone, NOME_AVVISO)
    with open(pagina, "w", encoding="utf-8", newline="\n") as file:
        file.write(pagina_avviso(clone, elenco, applicati))
    if not silenzioso:
        print("Avviso scritto in %s (si apre da solo)." % pagina)
        webbrowser.open("file://" + pagina)
    return 0


# ---------------------------------------------------------------- libretto in PDF
# Impaginatore minimo: A4, Helvetica per il testo, Courier per i comandi.
LARG, ALT = 595, 842
MARGINE_SX, MARGINE_DX, MARGINE_ALTO, MARGINE_BASSO = 56, 56, 64, 62
LARGHEZZA_UTILE = LARG - MARGINE_SX - MARGINE_DX

# Larghezze dei caratteri Helvetica (millesimi di punto): bastano per andare a capo
# senza sbordare. Per i caratteri accentati si usa la larghezza di una vocale.
LARGHEZZE = {
    " ": 278, "!": 278, '"': 355, "#": 556, "$": 556, "%": 889, "&": 667, "'": 191,
    "(": 333, ")": 333, "*": 389, "+": 584, ",": 278, "-": 333, ".": 278, "/": 278,
    ":": 278, ";": 278, "<": 584, "=": 584, ">": 584, "?": 556, "@": 1015,
    "A": 667, "B": 667, "C": 722, "D": 722, "E": 667, "F": 611, "G": 778, "H": 722,
    "I": 278, "J": 500, "K": 667, "L": 556, "M": 833, "N": 722, "O": 778, "P": 667,
    "Q": 778, "R": 722, "S": 667, "T": 611, "U": 722, "V": 667, "W": 944, "X": 667,
    "Y": 667, "Z": 611, "[": 278, "\\": 278, "]": 278, "^": 469, "_": 556, "`": 333,
    "a": 556, "b": 556, "c": 500, "d": 556, "e": 556, "f": 278, "g": 556, "h": 556,
    "i": 222, "j": 222, "k": 500, "l": 222, "m": 833, "n": 556, "o": 556, "p": 556,
    "q": 556, "r": 333, "s": 500, "t": 278, "u": 556, "v": 500, "w": 722, "x": 500,
    "y": 500, "z": 500, "{": 334, "|": 260, "}": 334, "~": 584, "€": 556,
}
LARGHEZZE.update({"$": 556, "0": 556, "1": 556, "2": 556, "3": 556, "4": 556,
                  "5": 556, "6": 556, "7": 556, "8": 556, "9": 556})


def larghezza(testo, dimensione, grassetto=False):
    somma = sum(LARGHEZZE.get(carattere, 556) for carattere in testo)
    return somma * dimensione / 1000.0 * (1.02 if grassetto else 1.0)


def spezza(testo, dimensione, utile=LARGHEZZA_UTILE, grassetto=False):
    righe, corrente = [], ""
    for parola in testo.split():
        pezzi = [parola]
        # una parola piu' lunga della riga (un percorso, un indirizzo) si taglia a pezzi
        if larghezza(parola, dimensione, grassetto) > utile:
            pezzi, resto = [], parola
            while resto:
                taglio = len(resto)
                while taglio > 1 and larghezza(resto[:taglio], dimensione, grassetto) > utile:
                    taglio -= 1
                pezzi.append(resto[:taglio])
                resto = resto[taglio:]
        for pezzo in pezzi:
            prova = (corrente + " " + pezzo).strip()
            if not corrente or larghezza(prova, dimensione, grassetto) <= utile:
                corrente = prova
            else:
                righe.append(corrente)
                corrente = pezzo
    righe.append(corrente)
    return righe or [""]


def _pulisci(testo):
    return (testo.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")
            .encode("cp1252", "replace").decode("cp1252"))


class Foglio:
    """Raccoglie righe di testo pagina per pagina e poi le trasforma in PDF."""

    def __init__(self):
        self.pagine = []
        self.righe = []
        self.nuova()

    def nuova(self):
        self.righe = []
        self.pagine.append(self.righe)
        self.y = ALT - MARGINE_ALTO

    def serve(self, altezza):
        if self.y - altezza < MARGINE_BASSO:
            self.nuova()

    def scrivi(self, testo, dimensione=10.5, font="F1", interlinea=1.36,
               dopo=6, colore=(0.11, 0.15, 0.2), x=MARGINE_SX, utile=None):
        utile = utile or (LARG - MARGINE_SX - x)
        for riga in spezza(testo, dimensione, utile, font == "F2"):
            passo = dimensione * interlinea
            self.serve(passo)
            self.y -= passo
            self.righe.append((x, self.y, font, dimensione, riga, colore))
        self.y -= dopo

    def filetto(self, dopo=8, colore=(0.78, 0.82, 0.87)):
        self.serve(6)
        self.righe.append(("FILETTO", MARGINE_SX, self.y, LARG - MARGINE_DX, self.y, colore))
        self.y -= dopo

    def a_capo(self, altezza=10):
        self.serve(altezza)
        self.y -= altezza

    def pdf(self, destinazione, titolo, autore):
        """Costruisce il PDF: catalogo, pagine, due caratteri, un flusso per pagina."""
        oggetti = ["", "", "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
                   "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>",
                   "<< /Type /Font /Subtype /Type1 /BaseFont /Courier /Encoding /WinAnsiEncoding >>"]
        numeri_pagine = []
        for indice, righe in enumerate(self.pagine, 1):
            comandi = []
            for elemento in righe:
                if elemento[0] == "FILETTO":
                    _, x1, y1, x2, y2, colore = elemento
                    comandi.append("%.3f %.3f %.3f RG 0.6 w %.2f %.2f m %.2f %.2f l S"
                                   % (colore[0], colore[1], colore[2], x1, y1, x2, y2))
                    continue
                x, y, font, dimensione, testo, colore = elemento
                comandi.append("BT /%s %.2f Tf %.3f %.3f %.3f rg %.2f %.2f Td (%s) Tj ET"
                               % (font, dimensione, colore[0], colore[1], colore[2], x, y, _pulisci(testo)))
            comandi.append("BT /F1 8 Tf 0.36 0.42 0.48 rg %.2f 34 Td (Danilo D'Auria - danilodauria.github.io) Tj ET"
                           % MARGINE_SX)
            comandi.append("BT /F1 8 Tf 0.36 0.42 0.48 rg %.2f 34 Td (%d) Tj ET"
                           % (LARG - MARGINE_DX - 10, indice))
            flusso = "\n".join(comandi)
            numero_contenuto = len(oggetti) + 1
            oggetti.append("<< /Length %d >>\nstream\n%s\nendstream" % (len(flusso), flusso))
            numero_pagina = numero_contenuto + 1
            oggetti.append("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %d %d] "
                           "/Resources << /Font << /F1 3 0 R /F2 4 0 R /F3 5 0 R >> >> /Contents %d 0 R >>"
                           % (LARG, ALT, numero_contenuto))
            numeri_pagine.append(numero_pagina)
        oggetti[0] = "<< /Type /Catalog /Pages 2 0 R >>"
        oggetti[1] = "<< /Type /Pages /Kids [%s] /Count %d >>" % (
            " ".join("%d 0 R" % n for n in numeri_pagine), len(numeri_pagine))

        with open(destinazione, "wb") as file:
            file.write(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
            posizioni = [0]
            for numero, corpo in enumerate(oggetti, 1):
                posizioni.append(file.tell())
                file.write(("%d 0 obj\n%s\nendobj\n" % (numero, corpo)).encode("cp1252", "replace"))
            inizio = file.tell()
            file.write(("xref\n0 %d\n" % (len(oggetti) + 1)).encode())
            file.write(b"0000000000 65535 f \n")
            for posizione in posizioni[1:]:
                file.write(("%010d 00000 n \n" % posizione).encode())
            file.write(("trailer\n<< /Size %d /Root 1 0 R /Info << /Title (%s) /Author (%s) >> >>\n"
                        "startxref\n%d\n%%%%EOF\n" % (len(oggetti) + 1, _pulisci(titolo),
                                                      _pulisci(autore), inizio)).encode("cp1252", "replace"))
        return os.path.isfile(destinazione) and os.path.getsize(destinazione) > 1200


def dati_libretto(radice, clone):
    testa = "?"
    if os.path.isdir(os.path.join(clone, ".git")):
        testa = git("rev-parse", "--short", "HEAD", cartella=clone, cattura=True)
    quanti = 0
    for cartella, sottocartelle, file in os.walk(clone):
        sottocartelle[:] = [c for c in sottocartelle if c != ".git"]
        quanti += len(file)
    programma = os.path.join(radice, "strumenti", "portatile.py")
    if not os.path.isfile(programma):
        programma = os.path.join(radice, NOME_SITO, "strumenti", "portatile.py")
    return {"data": time.strftime("%d/%m/%Y"), "unita": radice, "commit": testa,
            "file": quanti, "archivio": os.path.join(radice, NOME_ARCHIVI),
            "sito": os.path.join(radice, NOME_SITO),
            "programma": programma}


def blocchi_libretto(dati):
    """Il contenuto del libretto, come elenco di blocchi: PDF e HTML escono da qui."""
    return [
        ("occhiello", "Danilo D'Auria · Tecnologia Gentile"),
        ("titolo", "Il sito portatile"),
        ("lead", "Un clone completo di danilodauria.github.io su un disco esterno: si apre "
                 "senza Internet, si aggiorna da solo e si copia su altri supporti."),
        ("riga", "Disco", dati["unita"]),
        ("riga", "Preparato il", dati["data"]),
        ("riga", "Sito", dati["sito"]),
        ("riga", "Commit", dati["commit"]),
        ("riga", "File del sito", str(dati["file"])),
        ("riga", "Archivi", dati["archivio"]),
        ("nota", "Codice del programma: licenza MIT. Contenuti del sito: CC BY-NC-SA 4.0. "
                 "Logo FeniceOS © Danilo D'Auria."),

        ("h2", "1. Cosa contiene il disco"),
        ("voce", NOME_SITO + "/", "il clone completo: sito, guide, PDF, immagini e storia di Git."),
        ("voce", NOME_ARCHIVI + "/sito-AAAA-MM-GG.zip",
         "il sito in un file unico, senza la storia di Git, con accanto l'impronta sha256."),
        ("voce", CARTELLA_SPECCHIO + "/" + SPECCHIO,
         "il GitHub offline: copia nuda del repository, con tutti i rami e le etichette."),
        ("voce", CARTELLA_SPECCHIO + "/sito-AAAA-MM-GG.bundle",
         "tutta la storia in un file solo, da poter riportare su un altro computer."),
        ("voce", "AVVIA-Windows.cmd", "doppio clic su Windows: apre il sito dal disco."),
        ("voce", "avvia-mac.command", "doppio clic su macOS: apre il sito dal disco."),
        ("voce", "avvia-linux.sh", "su Linux: sh avvia-linux.sh."),
        ("voce", "strumenti/portatile.py e strumenti/guida.py",
         "il motore incluso con la procedura guidata: apre il sito e aggiorna la copia, "
         "su Windows e Linux."),
        ("voce", NOME_LIBRETTO, "questo libretto, per la carta."),

        ("h2", "2. Aprire il sito"),
        ("par", "Il programma accende un piccolo server locale, solo su questo computer "
                "(indirizzo 127.0.0.1), e apre il browser sulla pagina iniziale. Serve perché "
                "ricerca, copia offline e moduli funzionano con un indirizzo web, non con un "
                "doppio clic sul file."),
        ("codice", "python3 \"%s/strumenti/portatile.py\" --apri" % dati["sito"]),
        ("par", "Su Windows basta AVVIA-Windows.cmd. Se Python non è installato si può aprire "
                "index.html direttamente: si perde solo la copia offline."),

        ("h2", "3. Aggiornare dal repository GitHub"),
        ("codice", "python3 \"%s\" --aggiorna --applica" % dati["programma"]),
        ("par", "Il programma confronta il disco con GitHub, elenca i commit nuovi e li applica. "
                "Quando ci sono novità scrive una pagina di avviso (%s) e la apre nel browser: "
                "è la stessa idea della notifica di GitHub, senza account e senza Internet "
                "obbligatorio." % NOME_AVVISO),

        ("h2", "4. Aggiornamento automatico"),
        ("codice", "python3 \"%s\" --installa --unita \"%s\" --ora 09:00"
                   % (dati["programma"], dati["unita"])),
        ("par", "Una volta sola: da lì in poi il sito sul disco si aggiorna ogni giorno da solo e "
                "lascia l'avviso. --stato dice se l'attività è installata, --disinstalla la toglie. "
                "L'attività gira quando l'utente è collegato, perché le serve la rete."),

        ("h2", "5. Copiare tutto su un altro supporto"),
        ("codice", "python3 \"%s\" --copia --unita \"%s\" --a \"E:\""
                   % (dati["programma"], dati["unita"])),
        ("par", "Copia clone, archivi e libretto sul secondo disco. Due supporti identici riducono "
                "il rischio di perdere tutto a quello di perdere due dischi nello stesso posto."),

        ("h2", "6. Preparare un disco nuovo"),
        ("codice", "python3 \"%s\" --prepara --unita \"F:\"" % dati["programma"]),
        ("par", "Scarica il repository una volta sola (circa 60 MB), crea l'archivio del giorno, "
                "i tre lanciatori e questo libretto. Da quel momento il disco è autonomo."),

        ("h2", "7. Se qualcosa non torna"),
        ("voce", "«Unità non collegata o non scrivibile»",
         "controllare la lettera del disco e che non sia in sola lettura."),
        ("voce", "«Python non risulta installato»",
         "aprire index.html dal clone, oppure installare Python da python.org."),
        ("voce", "«Il clone ha modifiche locali»",
         "il disco è stato modificato a mano: decidere se tenerle o rifare il clone."),
        ("voce", "Porta occupata",
         "il programma ne cerca una libera da solo; se sono tutte occupate, chiudere l'altra copia."),

        ("h2", "8. Verifiche e impronte"),
        ("par", "L'archivio del giorno ha accanto un file .sha256. Su Windows:"),
        ("codice", "Get-FileHash \"%s\\sito-AAAA-MM-GG.zip\" -Algorithm SHA256" % dati["archivio"]),
        ("par", "Il valore deve coincidere con quello scritto nel file. Se non coincide il file è "
                "danneggiato: rifare --prepara."),
        ("h2", "9. Verificare e riparare il disco"),
        ("par", "Prima di fidarsi di un supporto, specialmente dopo un viaggio o un urto, si può "
                "controllare tutto in un passo: storia Git, modifiche locali, archivi, pacchetti "
                "dello specchio, lanciatori e libretto."),
        ("codice", "python3 \"%s\" --verifica --unita \"%s\"" % (dati["programma"], dati["unita"])),
        ("par", "Se qualcosa non torna, il programma ricrea il clone o lo specchio danneggiato e "
                "rigenera archivio, lanciatori e libretto, senza toccare altri file del disco."),
        ("codice", "python3 \"%s\" --ripara --unita \"%s\"" % (dati["programma"], dati["unita"])),
        ("par", "Quando il programma gira già dal disco preparato, riconosce da solo l'unità: "
                "in quel caso --unita si può omettere."),

        ("h2", "10. Il GitHub offline"),
        ("par", "Nella cartella %s c'è una copia nuda del repository: tutti i rami, "
                "tutte le etichette, tutta la storia. È un GitHub che vive sul disco e si può "
                "clonare senza Internet, per lavorare o per rileggere le versioni passate."
                % CARTELLA_SPECCHIO),
        ("codice", "git clone \"file:///%s/%s/%s\" github-offline"
                   % (dati["unita"].replace("\\", "/"), CARTELLA_SPECCHIO, SPECCHIO)),
        ("par", "Il programma lo fa per voi con --github-offline. Il pacchetto .bundle nella "
                "stessa cartella serve invece a portare la storia su un altro computer senza "
                "copiare migliaia di file."),

        ("h2", "11. Credenziali, senza scriverle da nessuna parte"),
        ("par", "Portatile non chiede mai la parola e non la salva in un file: usa lo stesso "
                "gestore di credenziali di git (Windows Credential Manager, libsecret su Debian, "
                "Keychain su macOS). Le credenziali servono solo per i repository privati."),
        ("codice", "python3 \"%s\" --login\npython3 \"%s\" --logout" % (dati["programma"], dati["programma"])),
        ("par", "--login controlla se ci sono e, se mancano, le chiede una volta sola; --logout "
                "le toglie dal gestore del computer. La parola non compare mai a schermo."),

        ("h2", "12. La finestra grafica e la procedura guidata"),
        ("codice", "python3 \"%s\" --guida\npython3 \"%s\" --gui" % (dati["programma"], dati["programma"])),
        ("par", "La procedura guidata accompagna in cinque passi: controlla Python, Git e la "
                "rete; elenca i dispositivi connessi (esterni e interni) con lo spazio libero; "
                "chiede conferma della copia completa; prepara clone, GitHub offline, archivi, "
                "motore e lanciatori; verifica tutto e propone di aprire il sito. La finestra "
                "grafica ha gli stessi comandi come pulsanti, con la procedura guidata per "
                "prima."),

        ("h2", "13. Cronologia e ritorno a una versione"),
        ("codice", "python3 \"%s\" --cronologia --unita \"%s\"\n"
                   "python3 \"%s\" --ripristina v1.1.0 --unita \"%s\""
                   % (dati["programma"], dati["unita"], dati["programma"], dati["unita"])),
        ("par", "--cronologia elenca i commit e le etichette. --ripristina riporta il clone a "
                "quel commit: se ci sono modifiche locali si ferma e lo dice, per non perdere "
                "niente. Per tornare all'ultima versione: --aggiorna --applica."),

        ("nota", "Programma: licenza MIT · Contenuti: CC BY-NC-SA 4.0 · Libretto generato il %s "
                 "dal programma stesso." % dati["data"]),
    ]


def html_libretto(blocchi):
    """La stessa cosa in HTML, per chi preferisce leggere a schermo e stampare dal browser."""
    fuori = []
    for blocco in blocchi:
        tipo = blocco[0]
        if tipo == "titolo":
            fuori.append("<h1>%s</h1>" % html.escape(blocco[1]))
        elif tipo == "occhiello":
            fuori.append('<p class="occhiello">%s</p>' % html.escape(blocco[1]))
        elif tipo == "lead":
            fuori.append('<p class="lead">%s</p>' % html.escape(blocco[1]))
        elif tipo == "h2":
            fuori.append("<h2>%s</h2>" % html.escape(blocco[1]))
        elif tipo == "par":
            fuori.append("<p>%s</p>" % html.escape(blocco[1]))
        elif tipo == "nota":
            fuori.append('<p class="nota">%s</p>' % html.escape(blocco[1]))
        elif tipo == "riga":
            fuori.append("<p><b>%s:</b> %s</p>" % (html.escape(blocco[1]), html.escape(blocco[2])))
        elif tipo == "voce":
            fuori.append("<p><b>%s</b> — %s</p>" % (html.escape(blocco[1]), html.escape(blocco[2])))
        elif tipo == "codice":
            fuori.append("<pre>%s</pre>" % html.escape(blocco[1]))
    return """<!doctype html><html lang="it"><head><meta charset="utf-8">
<title>Il sito portatile · libretto</title><style>
@page{size:A4;margin:18mm 16mm}body{font-family:Georgia,serif;max-width:44rem;margin:2rem auto;
padding:0 1.2rem;line-height:1.55;color:#1d2733}h1{font-size:2rem;margin:.2em 0}
h2{font-size:1.15rem;margin:1.6em 0 .4em;border-bottom:1px solid #c8d0d8;padding-bottom:.2em}
.occhiello{text-transform:uppercase;letter-spacing:.12em;font-size:.72rem;color:#7a5a1e}
.lead{font-size:1.05rem}pre{background:#eef1f4;padding:.7em .8em;border-radius:4px;white-space:pre-wrap;
font-size:.85rem}.nota{font-size:.85rem;color:#5b6773}</style></head><body>
%s</body></html>""" % "\n".join(fuori)


def libretto(radice, stampa=False, silenzioso=False):
    clone = os.path.join(radice, NOME_SITO)
    dati = dati_libretto(radice, clone)
    blocchi = blocchi_libretto(dati)

    with open(os.path.join(radice, "libretto-portatile.html"), "w", encoding="utf-8", newline="\n") as file:
        file.write(html_libretto(blocchi))

    foglio = Foglio()
    for blocco in blocchi:
        tipo = blocco[0]
        if tipo == "titolo":
            foglio.a_capo(6)
            foglio.scrivi(blocco[1], 26, "F2", 1.15, 10, (0.08, 0.14, 0.18))
        elif tipo == "occhiello":
            foglio.scrivi(blocco[1].upper(), 8, "F2", 1.6, 2, (0.48, 0.35, 0.12))
        elif tipo == "lead":
            foglio.scrivi(blocco[1], 12, "F1", 1.42, 10, (0.18, 0.22, 0.26))
        elif tipo == "h2":
            foglio.a_capo(6)
            foglio.scrivi(blocco[1], 13.5, "F2", 1.25, 3, (0.08, 0.14, 0.18))
            foglio.filetto(10)
        elif tipo == "par":
            foglio.scrivi(blocco[1], 10.5, "F1", 1.4, 8)
        elif tipo == "nota":
            foglio.scrivi(blocco[1], 8.5, "F1", 1.35, 6, (0.36, 0.42, 0.48))
        elif tipo == "riga":
            foglio.scrivi("%s: %s" % (blocco[1], blocco[2]), 9.5, "F1", 1.45, 3)
        elif tipo == "voce":
            foglio.scrivi(blocco[1], 10, "F2", 1.3, 1, (0.08, 0.14, 0.18))
            foglio.scrivi(blocco[2], 9.5, "F1", 1.32, 7, (0.2, 0.25, 0.3), x=MARGINE_SX + 14,
                          utile=LARG - MARGINE_DX - (MARGINE_SX + 14))
        elif tipo == "codice":
            for riga in blocco[1].splitlines():
                foglio.scrivi(riga, 8.4, "F3", 1.35, 1, (0.12, 0.2, 0.3),
                              x=MARGINE_SX + 8, utile=LARG - MARGINE_DX - (MARGINE_SX + 8))
            foglio.a_capo(6)

    destinazione = os.path.join(radice, NOME_LIBRETTO)
    if not foglio.pdf(destinazione, "Il sito portatile - libretto di istruzioni", "Danilo D'Auria"):
        print("Non riesco a creare il libretto in PDF.")
        return 1
    if not silenzioso:
        print("Libretto: %s (%.0f KB, %d pagine, sha256 %s)"
              % (destinazione, os.path.getsize(destinazione) / 1024.0, len(foglio.pagine),
                 impronta(destinazione)[:16] + "…"))
    if stampa:
        return manda_in_stampa(destinazione)
    return 0


def manda_in_stampa(percorso):
    try:
        if os.name == "nt":
            os.startfile(percorso, "print")
        else:
            subprocess.run(["lp", percorso], check=True)
        print("Mandato in stampa: %s" % percorso)
        return 0
    except (OSError, subprocess.CalledProcessError) as errore:
        print("Non sono riuscito a stampare (%s): apro il PDF, stampa da lì." % errore)
        apri_file(percorso)
        return 0


def apri_file(percorso):
    try:
        if os.name == "nt":
            os.startfile(percorso)
        elif sys.platform == "darwin":
            subprocess.run(["open", percorso], check=True)
        else:
            subprocess.run(["xdg-open", percorso], check=True)
    except OSError:
        print("Apri a mano: %s" % percorso)


# ---------------------------------------------------------------- copia su altro disco
def copia(unita, destinazione):
    radice = controlla_unita(unita)
    if not radice:
        return 1
    arrivo = controlla_unita(destinazione)
    if not arrivo:
        return 1
    if os.path.abspath(arrivo) == os.path.abspath(radice):
        print("Origine e destinazione sono lo stesso disco.")
        return 1
    for nome in (NOME_SITO, NOME_ARCHIVI, CARTELLA_SPECCHIO, "strumenti"):
        origine = os.path.join(radice, nome)
        if not os.path.isdir(origine):
            if nome in (NOME_SITO, NOME_ARCHIVI):
                print("Manca %s: prepara prima il disco di origine." % origine)
                return 1
            continue
        print("Copio %s verso %s..." % (nome, arrivo))
        shutil.copytree(origine, os.path.join(arrivo, nome), dirs_exist_ok=True)
    for nome in ("AVVIA-Windows.cmd", "avvia-mac.command", "avvia-linux.sh", NOME_LIBRETTO,
                 "libretto-portatile.html"):
        origine = os.path.join(radice, nome)
        if os.path.isfile(origine):
            shutil.copy2(origine, os.path.join(arrivo, nome))
    return 0


# ---------------------------------------------------------------- attivita' pianificata
def cartella_compito():
    base = os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()
    return os.path.join(base, "SitoPortatile")


def installa(unita, ora):
    if os.name != "nt":
        print("L'installazione automatica è prevista per Windows.")
        print("Su altri sistemi: cron con «python3 %s --aggiorna --applica --unita PERCORSO»." % SCRIPT)
        return 1
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", ora):
        print("L'ora va scritta come HH:MM, per esempio 09:00.")
        return 1
    dove = cartella_compito()
    os.makedirs(dove, exist_ok=True)
    lanciatore = os.path.join(dove, "aggiorna.cmd")
    registro = os.path.join(dove, "registro.txt")
    strumenti = os.path.join(unita, "strumenti")
    if os.path.isfile(os.path.join(strumenti, "portatile.exe")):
        ordine = '"%s" --sincronizza --unita "%s" --silenzioso' % (
            os.path.join(strumenti, "portatile.exe"), unita)
    else:
        motore = os.path.join(strumenti, "portatile.py")
        if not os.path.isfile(motore):
            motore = SCRIPT
        ordine = '"%s" "%s" --sincronizza --unita "%s" --silenzioso' % (
            sys.executable, motore, unita)
    with open(lanciatore, "w", encoding="utf-8", newline="") as file:
        file.write("@echo off\r\n")
        file.write('echo ==== %%DATE%% %%TIME%% ==== >> "%s"\r\n' % registro)
        file.write('%s >> "%s" 2>&1\r\n' % (ordine, registro))
    uscita, testo = comando_esterno(["schtasks", "/Create", "/SC", "DAILY", "/ST", ora,
                                     "/TN", COMPITO, "/TR", '"%s"' % lanciatore, "/F"])
    print(testo.strip())
    if uscita != 0:
        print("Non sono riuscito a creare l'attività pianificata.")
        return 1
    print("")
    print("Attività «%s» installata: ogni giorno alle %s." % (COMPITO, ora))
    print("  Lanciatore: %s" % lanciatore)
    print("  Registro:   %s" % registro)
    return 0


def disinstalla():
    if os.name != "nt":
        print("La rimozione dell'attività si fa solo su Windows.")
        return 1
    uscita, testo = comando_esterno(["schtasks", "/Delete", "/TN", COMPITO, "/F"])
    print(testo.strip())
    if uscita != 0:
        return 1
    print("Attività rimossa. Il sito sul disco resta al suo posto.")
    return 0


# ---------------------------------------------------------------- avvio
def main():
    argomenti = sys.argv[1:]
    if "--versione" in argomenti:
        print("Portatile %s" % VERSIONE)
        return 0
    if "--aiuto" in argomenti or "-h" in argomenti:
        print(__doc__)
        return 0

    unita = UNITA or unita_predefinita()
    ora = "09:00"
    altra = ""
    riferimento = ""
    quanti = 20
    for posizione, argomento in enumerate(argomenti):
        if posizione + 1 >= len(argomenti):
            break
        if argomento == "--unita":
            unita = argomenti[posizione + 1]
        elif argomento == "--ora":
            ora = argomenti[posizione + 1]
        elif argomento == "--a":
            altra = argomenti[posizione + 1]
        elif argomento in ("--ripristina", "--commit", "--rif"):
            riferimento = argomenti[posizione + 1]
        elif argomento == "--quanti":
            quanti = int(argomenti[posizione + 1]) if argomenti[posizione + 1].isdigit() else 20

    if "--guida" in argomenti:
        return _carica_guida().wizard(unita, terminale="--terminale" in argomenti)
    if "--login" in argomenti:
        return login()
    if "--logout" in argomenti:
        return logout()
    if "--stato" in argomenti:
        return stato(unita)
    if "--cronologia" in argomenti:
        return cronologia(unita, quanti)
    if "--ripristina" in argomenti:
        return ripristina(unita, riferimento, forza="--forza" in argomenti)
    if "--github-offline" in argomenti:
        return github_offline(unita, altra)
    if "--gui" in argomenti:
        return gui(unita or "")
    if "--disinstalla" in argomenti:
        return disinstalla()
    if "--installa" in argomenti:
        if not unita:
            print("Indica il disco da aggiornare: --installa --unita D:")
            return 1
        return installa(unita, ora)
    if "--prepara" in argomenti:
        return prepara(unita, con_specchio="--senza-specchio" not in argomenti)
    if "--copia" in argomenti:
        if not altra:
            print("Indica il disco di arrivo: --copia --unita D: --a E:")
            return 1
        return copia(unita, altra)
    if "--specchio" in argomenti or "--snapshot" in argomenti:
        return esegui_specchio(unita, con_pacchetto="--senza-pacchetto" not in argomenti,
                               silenzioso="--silenzioso" in argomenti)
    if "--sincronizza" in argomenti:
        return sincronizza(unita, con_pacchetto="--senza-pacchetto" not in argomenti,
                           silenzioso="--silenzioso" in argomenti)
    if "--aggiorna" in argomenti:
        return aggiorna(unita, applica="--applica" in argomenti, silenzioso="--silenzioso" in argomenti)
    if "--libretto" in argomenti:
        radice = controlla_unita(unita) if unita else REPO
        if not radice:
            return 1
        return libretto(radice, stampa="--stampa" in argomenti)
    if "--verifica" in argomenti:
        return verifica(unita)
    if "--ripara" in argomenti:
        return ripara(unita)
    if "--apri" in argomenti:
        return apri(unita, aprire_browser="--non-aprire" not in argomenti)

    print(__doc__)
    return 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except RuntimeError as errore:
        print("Errore: %s" % errore)
        sys.exit(1)
