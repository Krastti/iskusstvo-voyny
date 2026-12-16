"""Existing local-7 matches keep their original world, tariffs and openings."""

import pytest

from app.frontier import candidate, validate
from app.simulation import Game


@pytest.fixture
def legacy_game():
    def create(**options):
        layout, seed = options.get("layout", "duel"), options.get("seed", 1)
        board = next(b for i in range(64) if validate(b := candidate(seed, i, layout, version=5)))
        game = Game(dict(options, map="frontier"), board=board)
        for team in game.teams:
            team.industry = False
        return game

    return create
