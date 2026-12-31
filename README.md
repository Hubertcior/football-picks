# football-picks

Codzienne typy na mecze pięciu najlepszych lig (Anglia, Hiszpania, Włochy, Niemcy, Francja). **Kupony są wyłącznie wirtualne**: program nie loguje się do bukmachera i nie stawia pieniędzy.

**Strona:** https://hubertcior.github.io/football-picks/

## Czy model ma przewagę?

**Nie ma na to dowodu.** Backtest walk-forward objął sezony 2023/24–2025/26, czyli 5256 meczów.

| Model | Log loss 1X2 | Brier 1X2 | Singli | ROI singli | Przedział 95% |
|---|---|---|---|---|---|
| Baseline (same kursy) | 0,9660 | 0,5743 | 0 | – | – |
| Dixon-Coles | 0,9861 | 0,5878 | 1068 | -8,1% | -13,9% do -2,0% |
| Elo | 0,9849 | 0,5873 | 1181 | -5,4% | -11,1% do +0,4% |
| **Model końcowy** | **0,9654** | **0,5741** | **88** | **+3,8%** | **-17,1% do +25,0%** |

- Model końcowy prognozuje praktycznie tak samo dobrze jak same kursy. Różnica jest znikoma.
- ROI +3,8% pochodzi tylko z 88 typów, a przedział obejmuje zero. To może być przypadek.
- Dixon-Coles i Elo bez kursów są słabsze od rynku. Dixon-Coles wyraźnie traci.
- ROI jest liczone **bez podatku 12% od stawki**. Z podatkiem wynik byłby ujemny.
- **Typów będzie mało**: w backteście około 30 singli na sezon. Większość dni będzie pusta i to jest zamierzone.

Pełne wyniki są na stronie w zakładce Backtest.

## Co musisz jeszcze zrobić

Na co dzień nic: GitHub Actions uruchamia się sam o 7:17 (kursy i typy) oraz o 0:10 (wyniki i rozliczenia), a w porze meczów co godzinę sprawdza wyniki: w tygodniu 19:10–23:10, w weekend 15:10–23:10, czasu polskiego. Warto pamiętać, że:

- jeśli przebieg się nie uda, GitHub wyśle Ci e-mail, a szczegóły będą w zakładce Actions;
- po awansach drużyn latem mogą pojawić się nowe nazwy. Strona pokaże wtedy ostrzeżenie „Niedopasowana drużyna”, a nazwę dopisuje się w `picks/teams.py`;
- po zmianie klucza trzeba poprawić `.env` i wykonać `gh secret set -f .env`.

## Uruchomienie na komputerze

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python -m picks run        # rozlicz, pobierz, wytypuj, zapisz
.venv\Scripts\python -m picks settle     # tylko wyniki i rozliczenia
.venv\Scripts\python -m picks live       # wyniki skończonych meczów, jeśli jakieś czekają
.venv\Scripts\python -m picks backtest   # przelicz backtest
.venv\Scripts\python -m picks serve      # strona pod http://localhost:8000
.venv\Scripts\python -m pytest -n 4      # testy
node --test tests/coupon.test.js         # testy kuponów na stronie
```

Klucz do The Odds API musi być w pliku `.env` jako `ODDS_API_KEY=...`, a do football-data.org (wyniki) jako `FOOTBALL_DATA_KEY=...`. Te same nazwy mają sekrety na GitHubie. Przed ręcznym przebiegiem zrób `git pull`, bo bazę zmienia też automat.

## Zakładki

- **Mecze**: mecze do obstawienia i pasek kuponu.
- **Moje kupony**: postawione kupony, edycja i anulowanie.
- **Ranking**: tabela ligi, kupony wszystkich graczy (dziś, jutro, wszystkie), profile, zaproszenia i wylogowanie.
- **Model**: profil AI z dzisiejszym kuponem, typy z przewagą, ich statystyki i backtest.

Profil gracza i profil AI wyglądają tak samo: forma, saldo, trafienia dzień po dniu, skuteczność według kursów, dni tygodnia i rodzajów typów.

Przełącznik nad meczami wybiera tryb: **Liga (punkty)** albo **Prywatnie (zł)**.

## Typy do wyboru

- Wynik meczu i gole powyżej/poniżej 2,5: prawdziwe kursy z The Odds API.
- Podwójna szansa: wyliczona z prawdziwych kursów 1X2.
- Gole z liniami 0,5–5,5 oraz „obie drużyny strzelą”: **kurs modelu**, z marżą 6%. Nie zużywają kredytów API, ale nie są to kursy bukmachera.

- Kartki, rzuty rożne i faule w meczu z różnymi liniami: **kurs modelu**, też bez kredytów. Kartki to żółte i czerwone, po 1. Rozliczają się dopiero, gdy football-data.co.uk poda statystyki, zwykle po kilku dniach; do tego czasu kupon jest w grze. Gdy statystyk nie ma po 30 dniach, typ jest zwracany.
- Nie ma strzelców, spalonych ani goli głową: brakuje do nich danych.

## Udostępnianie kuponu
W „Moich kuponach” oraz w oknie po postawieniu lub trafieniu kuponu kliknij „Udostępnij”. Zobaczysz obrazek z biletem, który wyślesz np. na WhatsApp, pobierzesz albo zastąpisz samym tekstem z linkiem do aplikacji.

## Kopia kuponów prywatnych

„Moje kupony” → „Prywatnie” → „Eksportuj” zapisuje kupony do pliku JSON, a „Importuj z pliku” dokłada brakujące na innym urządzeniu. Kupony ligi są na serwerze i nie wymagają kopii.

## Nowe hasło

Administrator otwiera profil gracza, wybiera „Gracz nie pamięta hasła” i wysyła mu link (działa raz, 24 godziny). Administrator, który sam zapomniał hasła, tworzy kod poleceniem `python -m liga.sync reset NICK` i otwiera stronę z końcówką `#haslo/KOD`.

## Kupon AI na dziś

Codziennie rano model układa jeden kupon z dzisiejszych meczów: 1–3 typy o łącznym kursie około 2,0 i największej szansie trafienia. Prowadzi do niego przycisk na górze strony, a „Kopiuj kupon” przenosi typy na własny kupon (tak samo działa przy kuponach innych graczy). W lidze stawia go konto Model.

W backteście (sezony 2023/24–2025/26) trafiał w 51,3% z 548 dni, z ROI -2,7%. Przedział 95% (od −10,7% do +5,4%) obejmuje zero, więc **nie ma dowodu przewagi nad bukmacherem**.

## Na telefonie jak aplikacja

- **iPhone (Safari):** Udostępnij → „Do ekranu początkowego”.
- **Android (Chrome):** menu ⋮ → „Dodaj do ekranu głównego”.

Na iPhonie aplikacja z ekranu ma osobną pamięć: trzeba zalogować się ponownie, a kupony prywatne z Safari się nie przenoszą. Strona wymaga internetu.

## Kupony prywatne

W trybie **Prywatnie** są mecze na 7 dni do przodu. Typ AI jest podświetlony na żółto, a kliknięcie w kafelek meczu otwiera jego stronę ze wszystkimi typami. Typy z różnych meczów można łączyć, wpisać dowolną wirtualną stawkę i śledzić wynik w „Moje kupony”.

- Kupony są zapisane **tylko w tej przeglądarce**. Telefon i komputer mają osobne listy, a wyczyszczenie danych przeglądarki je usuwa.
- Rozliczają się przy otwarciu strony, gdy automat pobierze wyniki.
- Kupon można edytować albo anulować do 10 minut przed pierwszym meczem.

## Liga znajomych

Tryb **Liga** wymaga konta i liczy się do rankingu. Typy łączy się w kupon i stawia przyciskiem „Postaw”. Kupon kosztuje 1 punkt bez względu na liczbę typów. Nie ma pieniędzy, wpłat ani nagród.

- Konto zakłada się tylko z jednorazowym linkiem, ważnym 7 dni. Tworzy go każdy gracz w „Ranking” → „Znajomi” → „Zaproś kogoś spoza ligi” (do 5 niewykorzystanych naraz). Nowy gracz od razu jest znajomym zapraszającego.
- Znajomych z ligi dodaje się w tej samej zakładce albo w profilu gracza; druga strona musi przyjąć zaproszenie. Filtr „Tylko znajomi” działa w tabeli i w kuponach graczy.
- **Bitwa** (Ranking → Bitwy albo „Wyzwij znajomych” przy meczu): 2–6 znajomych typuje ten sam mecz po tych samych kursach: wynik, liczbę goli i czy obie strzelą. Trafiony typ daje tyle punktów, ile wynosi kurs, a remis rozstrzyga bliższy dokładny wynik. Typy rywali są zakryte do początku meczu. Bitwy nie wpływają na ranking. „Rewanż” pod rozstrzygniętą bitwą zaznacza tych samych rywali.
- **Typy łączone:** z jednego meczu możesz wziąć po jednym typie z każdego rodzaju, np. wygraną, gole i kartki. Kurs łączny uwzględnia, że te zdarzenia są powiązane.
- **Ulubiona drużyna** (własny profil → „Wybierz ulubioną drużynę”): koszulka klubu z jednej z 5 lig zastępuje Twój awatar. Na profilu widać też wygrane i przegrane bitwy.
- **Odznaki** na profilu: 8 naklejek, np. za trzy trafione kupony z rzędu, kurs co najmniej 10, wygraną bitwę albo tydzień lepszy niż AI.
- **Reakcje:** pod cudzym kuponem i pod bitwą, w której bierzesz udział, możesz zostawić jedną z pięciu emotek. Drugie kliknięcie ją cofa.
- **Powiadomienia** (Ranking → Bitwy, Znajomi albo własny profil → „Włącz”): o wyzwaniu na bitwę i jej wyniku, zaproszeniu do znajomych i wygranym kuponie. Na iPhonie działają po dodaniu aplikacji do ekranu początkowego. Serwer i automat potrzebują tego samego klucza `VAPID_PRIVATE_KEY`; bez niego strona ich nie proponuje.
- Kurs zapisuje serwer. Cały kupon można zmienić albo anulować do 10 minut przed jego pierwszym meczem.
- Kupony rozlicza automat co godzinę w porze meczów i po północy. Trafiony kupon daje kurs minus 1 pkt, przegrany zabiera 1 pkt.
- Ranking (tydzień albo sezon) ustawia graczy według współczynnika: punkty podzielone przez liczbę kuponów, od 20 rozliczonych. AI jest zawsze na górze, poza numeracją.
- Serwer: `liga/server.py` (FastAPI na Vercel). Baza i logowanie: Supabase. Schemat: `supabase/migrations/`.
- Budzik: baza zleca GitHubowi sprawdzenie wyników oraz poranne typy o 7:00. Potrzebuje tokena GitHuba (tylko to repozytorium, `Actions: Read and write`) w Supabase Vault pod nazwą `github_actions`. Gdy token wygaśnie, trzeba go tam podmienić; do tego czasu działa sam harmonogram GitHuba.
- Testy: `python -m pytest liga/tests` z adresem **pustej, testowej** bazy w `LIGA_TEST_DB` (testy kasują schemat `liga`).

## Jak to działa

1. **Wyniki** z football-data.co.uk rozliczają otwarte kupony. Zanim się tam pojawią, zastępują je szybkie wyniki z football-data.org, OpenLigaDB albo The Odds API.
2. **Kursy** z The Odds API są pobierane raz dziennie i tylko dla lig, które grają.
3. **Model** łączy kursy, Dixon-Coles, Elo i formę, a prawdopodobieństwa kalibruje. Uczy się na meczach od 2011 roku.
4. **Typ powstaje**, gdy kurs mieści się w 1.8–2.2, a prawdopodobieństwo × kurs przekracza 1.05.
5. **Zapis** trafia do `data/picks.sqlite`, `raport.md` i na stronę.

| Plik | Rola |
|---|---|
| `picks/config.py` | wszystkie ustawienia |
| `picks/daily.py` | codzienny przebieg |
| `picks/scores.py`, `sources.py`, `teams.py` | szybkie wyniki, ich źródła i nazwy drużyn |
| `picks/features.py`, `dixon_coles.py`, `model.py` | cechy i modele |
| `picks/selection.py` | zasady wyboru typów i wypłat |
| `picks/store.py`, `settle.py` | baza i rozliczenia |
| `picks/backtest.py` | backtest |
| `docs/` | strona (`bet.js` i `coupon.js`: własne kupony) |

## Znane braki

- Betclic w API to wersja francuska i nie podaje kursów na gole. Typy powyżej/poniżej 2.5 używają mediany rynku.
- Backtest używa średnich kursów rynkowych, a typy 1X2 na żywo kursu Betclic, więc wyniki nie będą w pełni porównywalne.
- Mecz, który o 0:10 jeszcze trwa albo nie ma wyniku, rozliczy się rano lub później, gdy wynik pojawi się w football-data.co.uk.
- Mecz bez kompletu kursów jest pomijany.
- Liga nie ma odzyskiwania hasła przez e-mail ani usuwania konta na stronie. Robi to administrator w panelu Supabase.
- Model nie zna kontuzji ani składów. Pomiar i plan są w [PLANY.md](PLANY.md).
- Stan na 26.12.2026: workflow sprawdzono ręcznie, ale przebieg z harmonogramu jeszcze się nie odbył. Nie powstał też żaden prawdziwy kupon, więc zapis i rozliczanie kuponów sprawdziły tylko testy na sztucznych danych.

Powody wyborów projektowych opisuje [DECISIONS.md](DECISIONS.md).
