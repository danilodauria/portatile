#!/usr/bin/env python3
"""Prove automatiche di Portatile e della procedura guidata, senza rete.

Le finestre sono finte: i dialoghi e le funzioni lunghe (prepara, verifica, apri)
sono sostituiti. Le prove grafiche girano se c'è Tkinter e un display (anche xvfb-run).
"""
import builtins
import os
import sys
import tempfile
import time
import tkinter as tk
from tkinter import filedialog

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

import guida  # noqa: E402
import portatile  # noqa: E402

guida.P = portatile
esiti = []


def segna(nome, ok, dettaglio=""):
    esiti.append((nome, bool(ok), str(dettaglio)))


def tutti(w):
    yield w
    for c in w.winfo_children():
        yield from tutti(c)


def testo_etichette(w):
    return "\n".join(x.cget("text") for x in tutti(w) if isinstance(x, tk.Label))


def bottone(w, inizio):
    return next((x for x in tutti(w) if isinstance(x, tk.Button)
                 and str(x.cget("text")).startswith(inizio)), None)


def clicca(w, testo):
    b = bottone(w, testo)
    if b is None:
        atteso("bottone %s presente" % testo, False)
        return False
    b.invoke()
    w.update()
    return True


def titolo_passo(w):
    return next((str(x.cget("text")) for x in tutti(w) if isinstance(x, tk.Label)
                 and str(x.cget("text")).startswith("Passo ")), "")


def valore(w, widget):
    return str(widget.cget("state"))


def atteso(nome, condizione, dettaglio=""):
    segna(nome, condizione, dettaglio)


def prova_unita():
    atteso("testo spazio", guida._testo_spazio(150 * 1024 * 1024) == "150 MB")
    c = guida.contenuto_copia()
    atteso("contenuto copia", any("Motore incluso" in x for x in c) and len(c) >= 6)
    # PowerShell di Windows: due unità, esterna D: e interna C:
    finto = lambda comando: (0, "D:|PENNA|2|16000000000|8000000000\nC:|Sistema|3|100000000000|40000000000\n")
    vero = portatile.comando_esterno
    portatile.comando_esterno = finto
    try:
        unita = guida._dispositivi_windows()
    finally:
        portatile.comando_esterno = vero
    atteso("Windows: due unità", len(unita) == 2, unita)
    atteso("Windows: D: esterna", any(u["tipo"] == "esterno" and u["percorso"].startswith("D:")
                                     for u in unita))
    atteso("Windows: C: interna", any(u["tipo"] == "interno" and u["percorso"].startswith("C:")
                                     for u in unita))


def prova_terminale():
    vero_c, vero_p, vero_v, vero_a = (guida.controlli_ambiente, portatile.prepara,
                                      portatile.verifica, portatile.apri)
    vero_in, vero_spazio = builtins.input, portatile.spazio_necessario
    try:
        guida.controlli_ambiente = lambda: [("Python", True, "3.12"), ("Git", False, "non trovato"),
                                             ("Rete verso GitHub", True, "raggiungibile")]
        atteso("terminale: senza Git esce 1", guida.guida_terminale() == 1)

        guida.controlli_ambiente = lambda: [("Python", True, "3.12"), ("Git", True, "git"),
                                             ("Rete verso GitHub", True, "raggiungibile")]
        with tempfile.TemporaryDirectory() as dest:
            chiamate = []
            portatile.spazio_necessario = lambda radice: 0
            portatile.prepara = lambda radice, con_specchio=True: (print("Copia finta"), 0)[1]
            portatile.verifica = lambda radice: (print("Verifica superata"), 0)[1]
            portatile.apri = lambda *a, **k: chiamate.append(a) or 0
            risposte = iter(["", "s", "n"])
            builtins.input = lambda prompt="": next(risposte)
            esito = guida.guida_terminale(dest)
            atteso("terminale: copia riuscita", esito == 0)
            atteso("terminale: non apre se risposta n", not chiamate)

            portatile.spazio_necessario = lambda radice: 10 ** 15
            risposte = iter([""])
            builtins.input = lambda prompt="": next(risposte)
            esito = guida.guida_terminale(dest)
            atteso("terminale: blocca per spazio insufficiente", esito == 1)
    finally:
        guida.controlli_ambiente, portatile.prepara, portatile.verifica, portatile.apri = vero_c, vero_p, vero_v, vero_a
        builtins.input, portatile.spazio_necessario = vero_in, vero_spazio


def prova_grafica():
    try:
        if not os.environ.get("DISPLAY") and not os.environ.get("WAYLAND_DISPLAY"):
            raise RuntimeError("nessun display")
    except Exception as errore:
        print("Prove grafiche saltate:", errore)
        return
    famiglie = []
    vero_tk, vero_fd = tk.Tk, filedialog.askdirectory
    vero_c = guida.controlli_ambiente
    vero_p, vero_v, vero_a, vero_s = (portatile.prepara, portatile.verifica,
                                      portatile.apri, portatile.spazio_necessario)
    vero_d = guida.dispositivi_connessi

    esito_lavoro = {"valore": 1}

    def prepara_finto(radice, con_specchio=True):
        print("Preparo la copia in", radice)
        if esito_lavoro["valore"] == 0:
            print("Specchio: creato")
            return 0
        print("Errore: git clone non riuscito (prova)")
        return 1

    def verifica_finta(radice):
        if esito_lavoro["valore"] == 0:
            print("Verifica superata")
            return 0
        print("Verifica NON superata")
        return 1

    Tk_originale = tk.Tk

    class Finestra(Tk_originale):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            self.after(150, lambda: esegui(self, famiglie[-1]))

    def esegui(w, stato):
        def clicca(testo):
            b = bottone(w, testo)
            if b is None:
                atteso("bottone %s presente" % testo, False)
                return False
            b.invoke()
            w.update()
            return True

        try:
            atteso("%s: passo 1" % stato["nome"], titolo_passo(w).startswith("Passo 1 di 5"))
            atteso("%s: Avanti attivo" % stato["nome"], valore(w, bottone(w, "Avanti")) == "normal")
            clicca("Avanti")
            atteso("%s: passo 2" % stato["nome"], titolo_passo(w).startswith("Passo 2 di 5"))
            elenco = next((x for x in tutti(w) if isinstance(x, tk.Listbox)), None)
            atteso("%s: elenco dispositivi" % stato["nome"], elenco is not None and elenco.size() >= 1)
            clicca("Scegli una cartella")
            atteso("%s: destinazione scelta" % stato["nome"],
                   "Destinazione: " + os.path.abspath(stato["dest"]) in testo_etichette(w))
            clicca("Avanti")
            atteso("%s: passo 3" % stato["nome"], titolo_passo(w).startswith("Passo 3 di 5"))
            atteso("%s: Avanti bloccato senza conferma" % stato["nome"],
                   valore(w, bottone(w, "Avanti")) == "disabled")
            casella = next((x for x in tutti(w) if isinstance(x, tk.Checkbutton)), None)
            casella.invoke()
            w.update()
            atteso("%s: spunta sblocca Avanti" % stato["nome"],
                   valore(w, bottone(w, "Avanti")) == "normal")
            clicca("Avanti")
            atteso("%s: passo 4" % stato["nome"], titolo_passo(w).startswith("Passo 4 di 5"))
            w.after(150, lambda: attendi(w, stato))
        except Exception as errore:
            atteso("%s: eccezione %r" % (stato["nome"], errore), False)
            w.destroy()

    def attendi(w, stato):
        if not w.winfo_exists():
            return
        b = bottone(w, "Avanti")
        if b is not None and valore(w, b) == "normal":
            registro = next((x for x in tutti(w) if isinstance(x, tk.Text)), None)
            testo = registro.get("1.0", "end") if registro is not None else ""
            atteso("%s: registro con le righe" % stato["nome"], "Preparo la copia" in testo or "Specchio" in testo)
            atteso("%s: registro con la verifica" % stato["nome"],
                   "Verifica superata" in testo or "Verifica NON superata" in testo)
            b.invoke()
            w.update()
            atteso("%s: passo 5" % stato["nome"], titolo_passo(w).startswith("Passo 5 di 5"))
            if stato["riprova"] and not stato["riprovato"]:
                atteso("%s: esito negativo" % stato["nome"],
                       "La copia non è completa" in testo_etichette(w))
                atteso("%s: nessun pulsante Apri" % stato["nome"], bottone(w, "Apri il sito adesso") is None)
                atteso("%s: pulsante Riprova" % stato["nome"], bottone(w, "Riprova") is not None)
                stato["riprovato"] = True
                esito_lavoro["valore"] = 0
                clicca(w, "Riprova")
                atteso("%s: Riprova torna al passo 4" % stato["nome"],
                       titolo_passo(w).startswith("Passo 4 di 5"))
                w.after(150, lambda: attendi(w, stato))
                return
            atteso("%s: esito positivo" % stato["nome"],
                   "La copia è pronta e verificata." in testo_etichette(w))
            atteso("%s: pulsante Apri" % stato["nome"], bottone(w, "Apri il sito adesso") is not None)
            clicca(w, "Apri il sito adesso")
            atteso("%s: Apri chiama portatile.apri" % stato["nome"], len(stato["apri"]) == 1)
            clicca(w, "Chiudi")
            return
        w.after(150, lambda: attendi(w, stato))

    try:
        guida.controlli_ambiente = lambda: [("Python", True, "3.12"), ("Git", True, "git"),
                                             ("Rete verso GitHub", True, "raggiungibile")]
        portatile.prepara, portatile.verifica = prepara_finto, verifica_finta
        portatile.apri = lambda *a, **k: famiglie[-1]["apri"].append(a) or 0
        portatile.spazio_necessario = lambda radice: 0
        guida.dispositivi_connessi = lambda unita="": [
            {"nome": "Finto", "percorso": unita or tempfile.gettempdir(), "tipo": "esterno",
             "etichetta": "", "totale": 10 ** 10, "libero": 10 ** 9, "scrivibile": True,
             "preparato": False}]
        tk.Tk = Finestra

        # 1) Primo tentativo fallisce, poi Riprova riesce.
        with tempfile.TemporaryDirectory() as dest:
            esito_lavoro["valore"] = 1
            stato = {"nome": "GUI errore+riprova", "dest": dest, "riprova": True,
                     "riprovato": False, "apri": []}
            famiglie.append(stato)
            filedialog.askdirectory = lambda **k: dest
            guida.wizard_gui()

        # 2) Destinazione senza spazio: il passo 3 lo dice e blocca Avanti.
        with tempfile.TemporaryDirectory() as dest:
            portatile.spazio_necessario = lambda radice: 10 ** 15
            class FinestraSpazio(Tk_originale):
                def __init__(self, *a, **k):
                    super().__init__(*a, **k)
                    self.after(150, self.prova)

                def prova(self):
                    bottone(self, "Avanti").invoke(); self.update()
                    bottone(self, "Scegli una cartella").invoke(); self.update()
                    bottone(self, "Avanti").invoke(); self.update()
                    testo = testo_etichette(self)
                    atteso("GUI spazio: messaggio spazio insufficiente", "spazio insufficiente" in testo, testo[-200:])
                    casella = next((x for x in tutti(self) if isinstance(x, tk.Checkbutton)), None)
                    casella.invoke(); self.update()
                    atteso("GUI spazio: Avanti resta disabilitato",
                           valore(self, bottone(self, "Avanti")) == "disabled")
                    bottone(self, "Chiudi").invoke()

            tk.Tk = FinestraSpazio
            filedialog.askdirectory = lambda **k: dest
            guida.wizard_gui()
    finally:
        tk.Tk, filedialog.askdirectory = vero_tk, vero_fd
        guida.controlli_ambiente = vero_c
        portatile.prepara, portatile.verifica, portatile.apri, portatile.spazio_necessario = vero_p, vero_v, vero_a, vero_s
        guida.dispositivi_connessi = vero_d


prova_unita()
prova_terminale()
prova_grafica()

falliti = [e for e in esiti if not e[1]]
for nome, ok, dettaglio in esiti:
    if not ok:
        print("FAIL", nome, dettaglio)
print("Prove eseguite: %d, fallite: %d" % (len(esiti), len(falliti)))
sys.exit(1 if falliti else 0)
