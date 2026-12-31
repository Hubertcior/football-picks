# Plany

Pomysły sprawdzone lub omówione, ale niewdrożone.

## Kontuzje w modelu

**Stan na 31.12.2026: tylko plan.** Model nie używa kontuzji.

### Co już zmierzono

Składy i ławki z [transfermarkt-datasets](https://github.com/dcaribou/transfermarkt-datasets) (CC0, 5 lig, sezony 2013/14–2025/26, dane dla ok. 92% meczów). Brak zawodnika to jego nieobecność w kadrze meczowej, więc liczą się też kartki i decyzje trenera. Waga zawodnika to minuty z ostatnich 10 meczów ligowych tego sezonu oraz te minuty razy wartość rynkowa. Zawodnicy po transferze odpadają. Test walk-forward jak w backteście, ale bez cotygodniowej nauki.

Log loss 1X2 (mniej = lepiej):

| Wariant | 2017–2022 | 2023–2025 |
|---|---|---|
| Obecny model | 0,97062 | 0,96482 |
| + faktyczne braki w kadrze | 0,96921 | 0,96419 |
| + braki z poprzedniego meczu (znane rano) | 0,97050 | 0,96511 |

- Z faktycznymi brakami różnica na meczach z danymi to -0,00155 [-0,00234; -0,00075] i -0,00066 [-0,00214; +0,00075]. W nowszych sezonach może to być przypadek.
- To wynik optymistyczny: kadrę meczową znamy około godziny przed meczem, a model typuje rano.
- Powyżej/poniżej 2,5: bez poprawy.
- Kupon dnia 2023–2025: ROI -1,7% zamiast -2,7%, w granicach przypadku.
- Bez kursów w modelu braki pomagają wyraźnie w obu okresach (-0,0035 i -0,0027), więc kursy zawierają już dużą część tej wiedzy.

### Kroki

1. **Źródło na żywo.** Transfermarkt-datasets kończy się na lipcu 2026 i nie jest teraz aktualizowany. Kandydat: API-Football. Do sprawdzenia: czy darmowy plan obejmuje bieżący sezon i kontuzje w 5 ligach, jaki ma limit zapytań i czy oddaje dane historyczne.
2. **Klucz.** Konto zakłada właściciel, a klucz trafia do sekretów repozytorium na GitHubie.
3. **Poranny zapis, bez wpływu na typy.** Osobny plik, który tylko rośnie, jak `data/kursy.csv` (`picks/odds_log.py`): dzień, liga, mecz, drużyna, zawodnik, powód, status. Błąd źródła nie może zatrzymać porannych typów.
4. **Pomiar po kilku miesiącach.** Czy poranna lista poprawia log loss ponad same kursy? Potrzebne będą też minuty zawodników z bieżącego sezonu, żeby ważyć braki.
5. **Wdrożenie tylko wtedy, gdy poprawa jest pewna** (cały przedział ufności poniżej zera). Jeden sezon może nie wystarczyć, bo spodziewany zysk jest mały.
