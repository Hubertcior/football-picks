import pytest

from picks.teams import MAPPING, map_team


@pytest.mark.parametrize("league", ["E0", "SP1", "I1", "D1", "F1"])
def test_wszystkie_druzyny_sezonu(league, teams):
    """Każda nazwa z API trafia w inną drużynę, a razem dają pełny skład ligi."""
    known = set(teams[league]["history"])
    mapped = [map_team(league, n, known) for n in teams[league]["api"]]
    assert sorted(mapped) == teams[league]["current"]


def test_cele_mapowania_istnieja(teams):
    for league, names in MAPPING.items():
        assert set(names.values()) <= set(teams[league]["history"]), league


def test_nieznana_druzyna_nie_jest_zgadywana():
    assert map_team("E0", "Manchester", {"Man City", "Man United"}) is None
    assert map_team("E0", "Real Madrid", {"Arsenal"}) is None


def test_akcenty():
    assert map_team("SP1", "Atletico Madrid", {"Ath Madrid"}) == "Ath Madrid"
    assert map_team("SP1", "Alavés", {"Alaves"}) == "Alaves"
