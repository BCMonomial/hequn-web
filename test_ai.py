"""
内置 AI 单元测试与 100 手对弈基准验证（无第三方依赖，可直接 python3 -m unittest 运行）。
"""

import random
import time
import unittest

from ai import (
    ai_nickname,
    ai_user_id,
    choose_move,
    is_ai_user,
    normalize_difficulty,
)
from game_logic import (
    apply_color,
    calculate_score,
    check_three_in_line,
    init_board,
    is_board_full,
)


def _apply(board, player_id, r, c, move_num):
    board[r][c]["occupied"] = player_id
    board[r][c]["move_number"] = move_num
    cells = check_three_in_line(board, player_id, (r, c))
    if cells:
        apply_color(board, player_id, cells)


class TestHequnWebAI(unittest.TestCase):
    def test_helpers(self):
        self.assertEqual(normalize_difficulty("EASY"), "easy")
        self.assertEqual(normalize_difficulty("困难"), "hard")
        self.assertEqual(normalize_difficulty(None), "normal")
        self.assertEqual(ai_user_id("hard"), "ai:hard")
        self.assertTrue(is_ai_user("ai:normal"))
        self.assertFalse(is_ai_user("user-123"))
        self.assertEqual(ai_nickname("normal"), "AI (普通)")

    def test_completes_obvious_three_in_line(self):
        board = init_board()
        _apply(board, "human", 0, 0, 1)
        _apply(board, "ai:hard", 5, 4, 2)
        _apply(board, "human", 0, 9, 3)
        _apply(board, "ai:hard", 5, 5, 4)
        _apply(board, "human", 9, 0, 5)

        move = choose_move(board, "ai:hard", "human", "hard", rng=random.Random(42))
        self.assertIn(move, ((5, 3), (5, 6)))

    def test_blocks_opponent_threat(self):
        board = init_board()
        # 对手即将落在 (4,5) 形成横向三连并抢走己方大块领地
        _apply(board, "ai:normal", 3, 4, 1)
        _apply(board, "human", 4, 3, 2)
        _apply(board, "ai:normal", 3, 5, 3)
        _apply(board, "human", 4, 4, 4)
        _apply(board, "ai:normal", 3, 6, 5)  # AI 先成三连染了 (2..4, 4..6)
        _apply(board, "human", 9, 9, 6)

        move = choose_move(board, "ai:normal", "human", "normal", rng=random.Random(7))
        self.assertEqual(move, (4, 5))

    def test_full_100_move_hard_vs_normal_game(self):
        board = init_board()
        players = ("ai:hard", "ai:normal")
        diffs = ("hard", "normal")
        rng = random.Random(42)

        t0 = time.perf_counter()
        for turn in range(1, 101):
            idx = (turn - 1) % 2
            me = players[idx]
            opp = players[1 - idx]
            move = choose_move(board, me, opp, diffs[idx], rng=rng)
            self.assertIsNotNone(move)
            r, c = move
            self.assertIsNone(board[r][c]["occupied"])
            _apply(board, me, r, c, turn)

        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        self.assertTrue(is_board_full(board))
        scores = calculate_score(board, players[0], players[1])
        print(
            f"[AI benchmark] 100-move hard vs normal completed in {elapsed_ms:.1f} ms "
            f"(hard {scores[players[0]]} : {scores[players[1]]} normal)"
        )


if __name__ == "__main__":
    unittest.main()
