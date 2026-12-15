import pytest

from app.terrain import MAPS, HOME, ADJ, cell, generate, mirror, route


@pytest.mark.parametrize("name", MAPS)
def test_equal_paths_and_all_deposits_accessible(name):
    board = generate(name)
    blocks = board.walls | {p for _, p, _ in board.nodes}
    assert len(blocks) == len(board.walls) + len(board.nodes)
    assert blocks == {mirror(p) for p in blocks}
    assert route(*HOME, blocks)
    for _, node, _ in board.nodes:
        one = route(HOME[0], node, blocks, adjacent=True)
        other = route(HOME[1], mirror(node), blocks, adjacent=True)
        assert one and len(one) == len(other)
        assert one[-1] in ADJ[node]
    for gate in board.gates:
        assert route(HOME[0], cell(32, gate), blocks)


def test_disconnected_and_occupied():
    assert route(1, 5, {5}) is None
    assert route(1, 5, set(ADJ[5])) is None
    path = route(1, 5, set(), busy={2})
    assert len(path) == 6 and 2 not in path
    assert route(1, 1, set()) == []
