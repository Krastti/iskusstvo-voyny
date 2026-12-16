"""A new seed is chosen once; replays, event patches and network deltas keep it."""
from unittest.mock import patch

from app.model import Options, public_world
from app.simulation import Game


def test_automatic_seed_uses_full_range_once_per_new_frontier():
    with patch("app.model.randbits", side_effect=[2**31 - 1, 0]) as draw:
        large = Options(layout="pairs")
        assert large.seed == 2**31 - 1
        assert Options.model_validate(large.model_dump()).seed == large.seed
        assert Options(map="frontier").seed == 0
        assert Options(map="frontier", seed=0).seed == 0
        assert Options(mode="watch", scenario=1).seed == 1
        assert draw.call_count == 2


def test_planner_does_not_get_hidden_animals_or_share_mutable_topology():
    game = Game(dict(mode="watch", layout="pairs", seed=17))
    planning = public_world(game, 0, planning=True)
    full = public_world(game, None)
    delta = public_world(game, None, observer_delta=True)
    assert planning["islands"] == frozenset(game.board.islands)
    assert isinstance(planning["islands"], frozenset)
    assert "islands" not in full
    assert not planning["wildlife"] and not planning["forest"]
    assert full["forest"] == sorted(game.board.forest) and not delta["forest"]
    assert full["wildlife"] == delta["wildlife"]
    restored = Game.restore(game.dump())
    assert restored.board == game.board and restored.options.seed == 17
    assert restored.islands == game.islands
