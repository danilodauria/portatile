# Portatile

Clone completo di [danilodauria.github.io](https://danilodauria.github.io) su un supporto esterno (HDD, SSD o pendrive): si apre anche senza Internet, si aggiorna da GitHub e si copia su altri dischi.

Programma in Python, solo libreria standard, senza dipendenze.

## Uso rapido

```bash
python3 portatile.py --prepara --unita D:\
python3 portatile.py --apri --unita D:\
python3 portatile.py --aggiorna --unita D: --applica
python3 portatile.py --libretto --unita D:
python3 portatile.py --copia --unita D: --a E:
python3 portatile.py --verifica --unita D:
python3 portatile.py --ripara --unita D:
```

Vedi `--aiuto` per l'elenco completo.

## Pubblicazione

I pacchetti `.exe`, `.deb`, `.dmg` e la versione PWA saranno pubblicati come gli altri programmi del sito, con gli stessi meccanismi di visualizzazione e aggiornamento.

Codice: licenza MIT. Contenuti del sito: CC BY-NC-SA 4.0.

Autore: Danilo D'Auria.
