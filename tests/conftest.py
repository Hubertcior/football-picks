import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

FIX = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="session")
def teams():
    return json.loads((FIX / "teams.json").read_text(encoding="utf-8"))


@pytest.fixture()
def sample():
    return json.loads((FIX / "odds_sample.json").read_text(encoding="utf-8"))


def synthetic(leagues=("E0",), seasons=(2023, 2024, 2025, 2026), teams=8, seed=1):
    """Sztuczna liga: każdy z każdym u siebie i na wyjeździe, kilka meczów dziennie."""
    rng = np.random.default_rng(seed)
    rows = []
    for lg in leagues:
        names = [f"{lg}{i}" for i in range(teams)]
        power = np.linspace(-.4, .4, teams)
        for s in seasons:
            pairs = [(a, b) for a in range(teams) for b in range(teams) if a != b]
            rng.shuffle(pairs)
            day, busy = pd.Timestamp(f"{s}-08-10"), set()
            for a, b in pairs:
                if a in busy or b in busy:
                    day, busy = day + pd.Timedelta(days=4), set()
                busy |= {a, b}
                rows.append({"league": lg, "season": s, "date": day, "home": names[a], "away": names[b],
                             "hg": float(rng.poisson(np.exp(.35 + power[a] - power[b]))),
                             "ag": float(rng.poisson(np.exp(.1 + power[b] - power[a]))),
                             "hst": float(rng.poisson(5)), "ast": float(rng.poisson(4)),
                             "kh": 2. + a % 2, "ka": 2. + b % 2, "rh": 5. + a % 3, "ra": 4. + b % 3, "fh": 11. + a, "fa": 12. + b,
                             "odds_h": 2.1, "odds_d": 3.4, "odds_a": 3.5, "odds_o": 1.95, "odds_u": 1.9})
    return pd.DataFrame(rows)
