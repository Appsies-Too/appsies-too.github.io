# ReCrush – baza miejsc

Co tydzień (poniedziałek w nocy) automat buduje z OpenStreetMap bazę miejsc dla całej Polski i zapisuje ją w `recrush/poi/`.
Apka ReCrush pobiera ją raz w tygodniu przez Wi-Fi (całą Polskę naraz, bez wysyłania lokalizacji) – można to wyłączyć w Ustawieniach.

- `cats.json` – kategorie i zapytania; generuje je `node tools/poi-cats.js` w repozytorium apki. **Po zmianie kategorii w apce skopiuj tu nowy plik** – apka korzysta z bazy z sieci tylko wtedy, gdy lista kategorii jest identyczna jak w jej wbudowanej bazie.
- `build-poi.py` – ten sam skrypt co w repozytorium apki.

Dane o miejscach: © współtwórcy OpenStreetMap, licencja ODbL (https://www.openstreetmap.org/copyright).
