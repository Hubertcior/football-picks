# Decyzje projektowe

Zasada ze specyfikacji: przy wątpliwościach wybieramy prostsze rozwiązanie i zapisujemy je tutaj.

## Dane
- **Kursy zamknięcia nie są używane.** Pliki football-data.co.uk zawierają kursy przedmeczowe (`AvgH`) i zamknięcia (`AvgCH`). Tych drugich nie znamy w chwili typowania, więc nie są ani cechą, ani ceną zakładu.
- **Backtest liczy wypłaty po kursie średnim (`Avg`)**, nie maksymalnym. Kurs maksymalny zawyżałby ROI.
- **Wyniki do rozliczeń: o 0:10 z The Odds API**, bo football-data.co.uk ma opóźnienie. Gdy oba źródła znają mecz, liczy się football-data. Model uczy się tylko na football-data.
- **Wyniki sprawdzamy co godzinę w porze meczów** (w tygodniu 19:10–23:10, w weekend 15:10–23:10, potem o 0:10). Bez skończonego meczu nie wysyłamy zapytania, a bez nowego wyniku nic nie publikujemy. Kursy pobieramy nadal raz dziennie: co godzinę kosztowałyby ponad 2000 kredytów miesięcznie, a mamy 500.
- **Wyniki budzi baza, nie tylko harmonogram GitHuba** (`liga.wake_results`, pg_cron co 20 minut). 27.12.2026 GitHub pominął cztery cogodzinne przebiegi, a poranny spóźnił się o 7 godzin. Baza zleca przebieg `live` tylko wtedy, gdy mecz zaczął się 110 minut do 5 godzin temu i nie ma wyniku, między 8:00 a północą. Harmonogram GitHuba zostaje jako zapas.
- **Poranne typy też budzi baza** (`liga.wake_picks`, 7:00 czasu polskiego). Harmonogram GitHuba o 7:17 zostaje jako zapas; drugi przebieg tego dnia korzysta z kursów z cache i nie zmienia ułożonego kuponu.
- **Źródła wyników po kolei** (`picks/sources.py`): football-data.org (jedno zapytanie na 5 lig), OpenLigaDB (tylko Bundesliga, bez klucza), The Odds API. Błąd albo wyczerpany limit oznacza przejście do następnego, a kolejny przebieg znów zaczyna od pierwszego. U każdego dostawcy mamy jedno konto; mnożenie darmowych kont grozi odcięciem dostępu.
- **Rozpoczęty mecz bez wyniku trafia do `data/oczekujace.json`**, bo odświeżenie oferty usuwa z niej mecze, które się zaczęły. Pamiętamy go 3 dni.
- **football-data.org pytamy do 6 razy**, bo jego serwery bywają niezgodne: w próbie 26.12.2026 co drugi twierdził, że skończony mecz się nie zaczął. Zbieramy wyniki ze wszystkich odpowiedzi.
- **Każde źródło oddaje ten sam zapis**, a nazwy drużyn zamienia `teams.py`. Nieznanej nazwy nie zgadujemy: mecz pomijamy, a nazwa trafia do `data/niedopasowane.txt`.
- **The Odds API jest ostatnie i kosztuje 2 kredyty za ligę.** Nie schodzi poniżej kredytów potrzebnych na poranne kursy do końca miesiąca (10 dziennie). W porze meczów pytamy je tylko, gdy żadne darmowe źródło nie odpowiedziało, i najwyżej raz na godzinę (`data/platne_wyniki.json`), choć budzik dzwoni co 20 minut. Stan kredytów zapisujemy po każdym płatnym zapytaniu, także bez nowego wyniku. Raz rozliczony typ się nie zmienia, nawet gdy wynik zostanie później poprawiony.
- **Niedopasowana drużyna oznacza pominięcie meczu i wpis w logu.** Program nigdy nie zgaduje nazwy.
- **Kurs typu:** 1X2 po kursie Betclic (`betclic_fr`, jedyny Betclic w API). Betclic nie podaje tam rynku goli, więc powyżej/poniżej 2.5 idzie po medianie rynku. Źródło kursu widać przy każdym typie.
- **Mecz bez kompletu kursów (1X2 i linia 2.5) jest pomijany.** Model potrzebuje obu rynków.
- **Kursy z każdego poranka zapisujemy w `data/kursy.csv`** (średnia rynku i kurs typu, zwykle Betclic). Powód: na sezonach 2017–2025 stawianie zawyżonych kursów pojedynczego bukmachera nie dało pewnego zysku (np. Bet365 +8,1% w latach 2017–2022 i -4,9% w 2023–2025), a archiwalnych kursów Betclica nie mamy. Do sprawdzenia po kilku miesiącach.
- **Darmowa lista meczów jest sprawdzana przed płatnym pobraniem kursów.** Liga bez meczów w ciągu 7 dni nie kosztuje kredytów; liga z meczami kosztuje 2.
- **Model typuje mecze z najbliższych 26 godzin**, które jeszcze się nie zaczęły. Zapas chroni przed opóźnieniem harmonogramu GitHuba.

## Model i backtest
- **Model końcowy** to regresja logistyczna (sklearn) na kursach, Dixon-Coles, Elo i formie z 5 meczów. Kalibracja: temperature scaling.
- **Podział dla sezonu S:** kalibracja na S-1 modelem z sezonów przed S-1, potem uczenie na wszystkich sezonach przed S. Na żywo działa ta sama procedura.
- **Wagi modelu uczą się co poniedziałek także na bieżącym sezonie**, na meczach sprzed tego poniedziałku; wynik, który dotrze później, dolicza następny poranny przebieg. Zysk jest znikomy: log loss 1X2 na sezonach 2017-2022 bez zmian (0,9706), na 2023-2025 0,96482 i 0,96461. Weszło, bo nie szkodzi. Odrzucone: potrójna waga bieżącego sezonu i słabnąca waga starszych sezonów (na 2017-2022 nie lepsze). Kursów Pinnacle nie ma w danych od sezonu 2026/27.
- **„Ostatnie 3 sezony” to trzy ostatnie pełne sezony**; trwający nie wchodzi do backtestu. Sezon 2010/11 służy tylko do rozgrzania ratingów.
- **Dixon-Coles jest przeliczany raz w tygodniu**, na meczach sprzed poniedziałku.
- **Ulepszenia modelu wybrano na sezonach 2017–2022, a potwierdzono jednorazowo na 2023–2025.** Weszły: historia od 2010 roku i uczenie także na ostatnim sezonie. Log loss 1X2 spadł z 0,9654 do 0,9648. To mała poprawa; model jest nadal niemal tak dokładny jak same kursy.
- **Sprawdzone i odrzucone, bo nie pomogły:** siła drużyn ze strzałów celnych, osobne poprawki dla lig, drzewa decyzyjne, inny sposób usuwania marży.
- **Backtest uruchamia się ręcznie**, a jego wynik jest w repo. Codzienny automat go nie liczy.

## Kupony
- **Do 7 singli i do 3 podwójnych.** Podwójne powstają z rozłącznych par najlepszych singli, więc te same mecze są w obu grupach.
- **Jeden typ na mecz**, bo typy z tego samego meczu są od siebie zależne.
- **Jeśli kupony na dany dzień już istnieją, kolejny przebieg nic nie dopisuje.**
- **Mecz przełożony o więcej niż dzień albo bez wyniku przez 30 dni to zwrot stawki**, poza skutecznością i ROI.
- **Bankroll startowy to 10 000 wirtualnych zł.** Specyfikacja go nie podaje.
- **Limit 10 dziennie dotyczy łącznie singli i kuponów podwójnych.**
- **„Kurs meczu 1.8-2.2” dotyczy każdego pojedynczego typu**, także wewnątrz kuponu podwójnego.
- **Zapisanych typów nie da się zmienić**: pilnują tego wyzwalacze w SQLite. Rozliczenia są w osobnej tabeli.

## Profile i wykresy
- **Statystyki liczy przeglądarka z listy kuponów**, więc profil gracza i AI mają te same wykresy. Kupon należy do dnia swojego ostatniego meczu.
- **Profil AI jest publiczny (`docs/data/model.json`)**, bo zakładka Model działa bez logowania. Profile graczy widzi tylko liga.
- **Trafione są niebieskie i w górę, przegrane czerwone i w dół.** Zielony z czerwonym myli się przy daltonizmie.

## Dodatkowe typy na gole
- **Kursy liczy model, bo pobieranie ich kosztowałoby kredyty za każdy mecz** (ok. 185 meczów miesięcznie razy liczba rynków; mamy 500 kredytów).
- **Rozkład wyników jest dopasowany do szans modelu na 1, X, 2 i powyżej 2.5**, więc typy w meczu są ze sobą zgodne. Na sezonach 2023–2025 powyżej 1.5: przewidziane 77,6%, było 77,6%; powyżej 3.5: 32,4% i 31,6%; obie strzelą: 52,8% i 54,9%.
- **Kupon AI też z nich korzysta.** Różnica wobec wersji bez nich mieści się w przypadku (2023–2025: ROI -2,7% wobec +2,7%, przedziały po ok. ±8 punktów).
- **Kolejność wdrożenia: migracja bazy, serwer, strona.** Bez migracji zapis kuponu AI z nowym typem by się nie udał. Strona pokazuje nowe typy w lidze dopiero, gdy serwer je obsługuje (`extra` w `/api/me`).

## Kartki, rzuty rożne i faule
- **Oczekiwana liczba z regresji Poissona:** tempo obu drużyn w stosunku do ligi, średnia ligi i to, jak wyrównany jest mecz. Ustawienia dobrane na sezonach 2017-2022 i raz potwierdzone na 2023-2025 (5255 meczów): powyżej 4.5 kartki przewidziane 42,0%, było 41,8%; powyżej 9.5 rożnego 50,3% i 49,8%; powyżej 23.5 faulu 50,3% i 48,8%.
- **Faule i kartki model przewiduje wyraźnie lepiej niż średnia ligi, rożne tylko trochę.** Kursy są jednak modelu, więc nie mówią nic o przewadze nad bukmacherem.
- **Kupon AI na dziś ich nie używa,** bo rozliczają się dopiero po kilku dniach, a kupon dnia ma mieć wynik w nocy.

## Nowe hasło
- **Jednorazowy link od administratora zamiast e-maila,** żeby nie potrzebować zewnętrznej usługi pocztowej. W bazie jest tylko skrót kodu.
- **Administrator może w ten sposób wejść na konto gracza.** W lidze znajomych to akceptujemy; kont innych administratorów to nie dotyczy.
- **Urządzenia zalogowane przed zmianą hasła mogą pozostać zalogowane.**

## Eksport i import
- **Tylko kupony prywatne.** Kupony ligi są na serwerze, a ich import pozwalałby dopisać kupon po meczu.
- **Import tylko dokłada:** kupon, który już jest na urządzeniu, zostaje bez zmian. Plik z choć jednym błędnym kuponem jest odrzucany w całości.

## Wygląd
- **Motyw to album z naklejkami:** jasne tło, koszulki w barwach klubów (bez herbów, bo to znaki towarowe), kupon jako żółty bilet. Koszulki są w `docs/kits.js`; klub bez wpisu dostaje stałe kolory z nazwy.
- **Na górze jest najbliższy mecz,** żeby pierwszy typ dało się wybrać bez przewijania. Koszulka stoi nad swoim kursem.
- **Motyw jasny albo ciemny** bierze się z ustawień systemu, a przełącznik w nagłówku zapamiętuje własny wybór.
- **Efekty (`docs/fx.js`) odpowiadają na działanie gracza:** kurs leci na kupon, po postawieniu pojawia się bilet, po trafieniu konfetti. Przy systemowym „ogranicz ruch” znikają.
- **Zabawa bez sztuczek kasyna.** Podsumowanie po powrocie liczy też przegrane, odliczanie pokazuje prawdziwy czas meczu, a na kuponie widać szansę i możliwą stratę. Nie ma namawiania do odegrania się ani nagród za samą liczbę kuponów.
- **Fonty Sofia Sans są w repo (licencja OFL),** więc strona nie łączy się z serwerem Google.
- **Karta meczu pokazuje trzy wyniki i podpowiedź AI, reszta jest w działach** (gole, podwójna szansa, kartki, rożne, faule), z których widać jeden naraz.
- **Na telefonie menu jest na dole,** a pasek kuponu tuż nad nim.
- **Podpowiedź AI to najbardziej prawdopodobny typ z kursem od 1,25** (wcześniej 1,5). Przy wyraźnym faworycie stary próg podpowiadał typ z ok. 30% szans.

## Kupon AI na dziś
- **1–3 typy z różnych meczów, łączny kurs 1,85–2,20, największa szansa trafienia.** Gdy nic nie pasuje, zakres to 1,60–2,60. Typy z kursem poniżej 1,25 odpadają.
- **Kupon bywa singlem.** Wymuszenie co najmniej 2 typów dało na sezonach 2017–2022 ROI -13%, a wersja 1–3 typy około -1%.
- **Obejmuje mecze z dzisiejszego dnia w Polsce i nie zmienia się po ułożeniu.**

## Własne kupony użytkownika
- **Zapis w przeglądarce (localStorage)**, bo strona nie ma serwera ani kont. Są osobno od kuponów i statystyk modelu.
- **„Najlepiej dopasowany typ” to najbardziej prawdopodobny wynik z kursem od 1.5.** Bez tego progu byłby to prawie zawsze oczywisty faworyt. To nie to samo co typ modelu, który wymaga przewagi 1.05.
- **Kursy na 7 dni kosztują do 10 kredytów dziennie**, czyli do 310 miesięcznie z limitu 500.
- **Rozliczanie, zwroty i podatek działają jak w kuponach modelu.**

## Liga znajomych
- **Strona zostaje na GitHub Pages, a serwer FastAPI działa osobno na Vercel.** Hasła obsługuje Supabase Auth; nasz serwer ich nie zapisuje.
- **Zasad pilnują wyzwalacze w bazie**, według jej zegara. Kurs też wstawia baza, więc przeglądarka nie może go podmienić.
- **Edycja całego kuponu zamyka się 10 minut przed jego pierwszym meczem.** Nowy kupon można postawić do rozpoczęcia meczu, ale postawiony później niż 10 minut przed nim nie da się już zmienić.
- **Przy edycji mecz z niezmienionym zestawem typów trzyma stary kurs**, a zmieniony bierze bieżący.
- **Kupon to 1 punkt i liczy się w rankingu jako jeden wynik.** Zysk to łączny kurs minus 1. W kuponie jest najwyżej 20 typów. Dwóch identycznych kuponów nie można mieć.
- **O miejscu decyduje współczynnik (punkty na kupon), a nie suma punktów**, żeby nie opłacało się stawiać masowo. Poniżej 20 kuponów gracz jest niżej, w kolejności punktów: jeden szczęśliwy kupon nie daje pierwszego miejsca.
- **AI jest zawsze pierwsze, bez numeru.** To punkt odniesienia, a nie zwycięzca, więc obok widać jego prawdziwy wynik.
- **Tydzień liczy się od poniedziałku, sezon od 1 lipca**, według ostatniego meczu kuponu i czasu polskiego.
- **Konto Model stawia jeden kupon dziennie (kupon AI)**, ten sam, który widać na stronie. Do 26.12.2026 stawiało osobny kupon na każdy mecz; te kupony zostały.
- **Wszyscy gracze widzą nawzajem swoje kupony od razu po postawieniu**, także przed meczem. Formularz rejestracji o tym informuje. E-maile nie są nikomu pokazywane.
- **Kody zaproszeń są w bazie tylko jako skrót SHA-256**, a tabele są zamknięte dla przeglądarki.

## Znajomi
- **Znajomi to filtr, a nie prywatność.** Wspólny ranking i kupony wszystkich widać jak dotąd; „Tylko znajomi” zawęża tabelę i listę kuponów.
- **Znajomość wymaga przyjęcia.** Jedna para to jeden wiersz w bazie, więc dwa zaproszenia wysłane naraz też kończą się znajomością. Odrzucenie i usunięcie kasują wiersz, bez powiadamiania drugiej strony.
- **Do ligi zaprasza każdy gracz, nie tylko administrator.** Limit 5 niewykorzystanych linków chroni przed hurtowym zakładaniem kont. Rejestracja bez zaproszenia nadal jest zamknięta.

## Bitwy
- **Punkty to suma kursów trafionych typów, a nie iloczyn.** Typy z jednego meczu są powiązane, więc pomnożony kurs byłby zawyżony.
- **Kursy zamrażają się w chwili wyzwania**, żeby wszyscy grali o to samo. Wstawia je baza.
- **Typy rywali wydaje serwer dopiero po rozpoczęciu meczu,** więc nie da się ich podejrzeć ani skopiować. Do tego czasu każdy może zmienić swoje.
- **Punkty i zwycięzca są liczone przy odczycie** (`liga/battles.py`) z typów i wyniku meczu. Nocne rozliczanie nie musiało się zmienić.
- **Kto nie zdążył wytypować, nie ma porażki.** Gdy gotowa jest jedna osoba, bitwa przepada.
- **Bez kartek, rożnych i fauli,** bo ich statystyki przychodzą po kilku dniach. Jeden gracz może rzucić jedno wyzwanie na mecz.
- **O wyniku bitwy dowiaduje się też przegrany,** ale bez zachęty do odegrania się. „Rewanż” jest tylko w aplikacji, tak samo dla wygranego i przegranego.
- **Bitwy nie dają punktów ligi,** żeby nie dało się ich nabijać kolegom.

## Typy łączone z jednego meczu
- **Po jednym typie z każdego rodzaju:** wynik, liczba goli, obie strzelą, kartki, rożne, faule. Typ zastępuje tylko inny typ swojego rodzaju. Dotyczy kuponów graczy; model i kupon AI nadal biorą jeden typ na mecz.
- **Kurs łączny to nie iloczyn.** Wynik, gole i „obie strzelą” liczymy z rozkładu wyników meczu (`matches.grid`), bo wygrana faworyta i dużo goli często idą w parze.
- **Kartki i faule mają poprawkę 0,8**, zmierzoną na 13 200 meczach z 8 sezonów, każdy liczony modelem bez jego sezonu: zwykły iloczyn zaniżał szansę pary nawet o 46%. Pozostałe pary odbiegały od iloczynu najwyżej o ok. 8%, mniej niż dwie marże, więc się mnożą.
- **Dołożenie typu nigdy nie obniża kursu**, a typów, których nie da się trafić razem, nie można połączyć.
- **Każdy typ trzyma swój udział w kursie łącznym,** więc iloczyn typów nadal jest kursem kuponu i rozliczanie się nie zmieniło. Kartki i faule dostają zwrot zawsze razem.
- **Wzór jest w dwóch miejscach:** w bazie (`liga.price`, rozstrzyga) i w `docs/coupon.js` (ekran). Test porównuje oba.

## Ulubiona drużyna
- **Koszulka klubu to zdjęcie profilowe.** Rysujemy ją sami w barwach klubu, bez herbów i zdjęć, więc nie ma przesyłania plików ani problemu z prawami. Bez drużyny zostaje koszulka z inicjałem.
- **Lista klubów jest w `docs/kits.js` (barwy) i `liga/clubs.py` (co przyjmie serwer).** Test pilnuje, że są takie same. Po zmianie składu lig trzeba poprawić oba pliki; kto wybrał klub, który spadł, zachowuje go.
- **Bilans bitew na profilu liczy całe bitwy**, a „Bilans ze znajomymi” porównuje graczy parami. Remis to równy najlepszy wynik. Widzi go cała liga.

## Odznaki
- **Nagradzają trafność, nie częstość grania.** Nie ma odznak za logowanie, serię dni ani liczbę kuponów, żeby nie zachęcać do stawiania na siłę. Nic nie dają w rankingu.
- **Liczone przy odczycie** (`liga/badges.py`) z rozliczonych kuponów i bitew, bez tabeli w bazie. Zaliczają się więc też wcześniejsze sukcesy.
- **„Lepszy wynik niż AI”** porównuje punkty z zakończonego tygodnia (od poniedziałku), gdy obie strony mają wszystko rozliczone, a gracz co najmniej 3 kupony. Tydzień bez kuponu AI się nie liczy.
- **Inni widzą tylko zdobyte odznaki**, brakujące widzi sam gracz.

## Udostępnianie kuponu
- **Obrazek powstaje w przeglądarce** (`docs/share.js`, canvas), bez serwera i bez publicznej strony kuponu. Link prowadzi na stronę główną.
- **Na obrazku nie ma nicku, stawki ani kwot**, tylko typy, kurs i wynik. Jest też dopisek, że to zabawa za wirtualne punkty, żeby nikt nie wziął go za kupon od bukmachera.
- **Najpierw podgląd, potem „Wyślij”.** Telefon pozwala otworzyć okno udostępniania tylko od razu po kliknięciu, więc obrazek musi być gotowy wcześniej. Gdzie nie da się wysłać pliku, zostaje pobranie i skopiowanie tekstu.

## Reakcje
- **Pięć gotowych emotek zamiast komentarzy,** więc nie trzeba niczego moderować. Jedna reakcja na gracza; zmiana jej zastępuje poprzednią.
- **Na własny kupon nie można reagować,** a na bitwę tylko będąc jej uczestnikiem.
- **Nicki przy reakcjach widzą tylko zalogowani.** Dokłada je `with_reactions` w serwerze, a nie wspólne zapytanie, z którego powstaje publiczny profil AI.
- **Reakcja nie wysyła powiadomienia,** żeby nie zasypywać telefonu.

## Powiadomienia
- **O zgodę pytamy dopiero po kliknięciu „Włącz”.** Tylko cztery powody: wyzwanie, wynik bitwy, zaproszenie do znajomych, wygrany kupon. Żadnych zachęt do gry.
- **Wygrany kupon i wynik bitwy ogłasza poranny przebieg,** bo rozliczenie jest w nocy. Tabele `win_notices` i `battle_notices` pilnują, żeby wiadomość poszła najwyżej raz.
- **Wyzwanie wygasa z początkiem meczu:** niedostarczone powiadomienie przepada, a kropka znika.
- **Błąd wysyłki niczego nie blokuje,** bo wysyłamy po zapisaniu zmian. Serwer łączy się tylko ze znanymi operatorami powiadomień.
- **Wylogowanie wypisuje urządzenie,** żeby następna osoba nie dostawała cudzych wiadomości.

## Menu
- **Cztery zakładki zamiast sześciu.** Liga i kupony prywatne miały ten sam ekran, więc łączy je przełącznik trybu, zapamiętywany w przeglądarce. Bez konta domyślny jest tryb prywatny.
- **Ikona i pełny ekran działają przez sam manifest, bez trybu offline.** Pamięć offline mogłaby pokazywać stare kursy i starą wersję strony. Po 30 minutach w tle aplikacja wczytuje się od nowa, o ile nikt nie układa kuponu.
- **Stare adresy (`#liga`, `#obstaw`, `#historia` itd.) i linki z zaproszeniem działają dalej.**

## Podatek
- Zgodnie ze specyfikacją ROI jest liczone bez podatku 12% od stawki.
- 10% jest potrącane od wygranej powyżej 2280 zł. Przy stawce 100 zł i kursach do 2.2 ten próg nie jest osiągany, ale reguła jest zaimplementowana i przetestowana.
