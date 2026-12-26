# SPEC: model typów piłkarskich (tylko wirtualne kupony)

## Jak pracować
- Zbuduj całość bez pytania o szczegóły. Przy wątpliwościach wybierz prostsze rozwiązanie i zapisz decyzję w DECISIONS.md.
- Pracuj etapami. Po każdym uruchom testy i zrób commit.
- Nie twierdź, że coś działa, dopóki tego nie uruchomisz. Braki wypisz w README.

## Konfiguracja: zrób sam
Użytkownik dostarcza tylko klucz w pliku .env i zalogowane `gh`. Resztę zrób bez niego:
- Sprawdź `gh auth status` i .env na samym początku. Jeśli czegoś brakuje, powiedz to od razu.
- Dodaj .env do .gitignore przed pierwszym commitem.
- Utwórz nowe publiczne repo "football-picks" i wypchnij kod. Jeśli nazwa jest zajęta, wybierz inną, nie ruszaj istniejących repo.
- Ustaw sekret poleceniem `gh secret set -f .env`, nigdy nie wypisuj klucza.
- Włącz GitHub Pages i uprawnienia zapisu dla workflow.
- Uruchom workflow ręcznie, sprawdź logi i popraw błędy.
- Otwórz stronę, sprawdź, że działa, i podaj jej adres w README i na końcu pracy.

## Cel
Aplikacja w Pythonie, która codziennie pobiera dane, typuje mecze z top 5 lig, zapisuje wirtualne kupony i je rozlicza.

## Zakaz
Żadnego logowania do bukmachera, stawiania prawdziwych pieniędzy ani automatyzacji jego strony.

## Dane
- Historia i wyniki: CSV z football-data.co.uk (E0, SP1, I1, D1, F1), co najmniej 5 sezonów.
- Bieżące kursy: The Odds API, klucz w zmiennej ODDS_API_KEY (.env i GitHub Secrets, nigdy w repo).
- Darmowy limit to 500 kredytów miesięcznie: jedno pobranie dziennie, rynki h2h i totals, region eu, cache. Kursy Betclic, jeśli są dostępne.
- Mapowanie nazw drużyn między źródłami, z testem i logiem niedopasowanych.
- Brak meczów (przerwa zimowa) nie może wywoływać błędu.

## Model
- Baseline: prawdopodobieństwa z kursów (po usunięciu marży).
- Poisson (Dixon-Coles) i Elo, potem model w sklearn.
- Rynki: 1X2 oraz powyżej/poniżej 2.5 gola.
- Tylko cechy znane przed meczem. Test sprawdzający brak wycieku danych.
- Kalibracja prawdopodobieństw.

## Backtest
- Walk-forward na ostatnich 3 sezonach.
- Metryki: skuteczność, ROI, log loss, Brier, liczba typów, największe obsunięcie, porównanie z baseline.
- ROI bez podatku 12%; 10% od wygranej powyżej 2280 zł.
- Uczciwy wniosek w README, także jeśli model nie ma przewagi.

## Kupony
- Do 10 dziennie, po 100 wirtualnych zł, kurs meczu 1.8-2.2.
- Tylko gdy prawdopodobieństwo modelu x kurs > 1.05. Nie dobijaj do 10 na siłę.
- Osobno śledź single i kupony z 2 różnych meczów.
- Zapis w SQLite z kursem z chwili typu. Zapisanych typów nie wolno zmieniać.

## Automat i raport
- GitHub Actions raz dziennie (działa przy wyłączonym komputerze): rozlicz, pobierz, wytypuj, zapisz bazę do repo.
- Raport raport.md: dzisiejsze typy, historia, skuteczność, ROI z 7 dni i od początku.
- Jedna komenda do ręcznego uruchomienia.

## Front
- Statyczna strona (HTML, CSS, JS) w docs/, bez serwera. Dane z JSON generowanego po każdym przebiegu.
- Po polsku, ciemny motyw, najpierw widok na telefon.
- Widoki: dzisiejsze kupony, historia (wygrana/przegrana/w grze), statystyki (skuteczność, zysk, ROI z 7 dni i od początku), wykres bankrolla, wyniki backtestu w porównaniu z baseline.
- Widoczne: data ostatniej aktualizacji, liczba typów i dopisek "kupony wirtualne".
- Stan pusty, gdy nie ma meczów.
- Publikacja przez GitHub Pages. Na darmowym planie wymaga publicznego repo; przy prywatnym opisz w README, jak otworzyć stronę lokalnie jedną komendą.
- Sprawdź wygląd na szerokości telefonu i komputera (zrzuty ekranu).

## Gotowe, gdy
- Strona pokazuje dane z przebiegu.
- Testy przechodzą.
- Backtest daje raport.
- Ręczne uruchomienie workflow kończy się sukcesem.
- README opisuje po polsku, co użytkownik musi jeszcze zrobić.
