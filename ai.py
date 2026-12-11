"""
合群之落内置 AI 模块
与 Paper 插件版 HequnAI 保持 1:1 算法一致：
- 支持 easy（简单）/ normal（普通）/ hard（困难）三档难度
- 五维动态权重启发式评估（净分差收益、防守堵三连、连线构型潜力、卡断对手潜力、中心权重）
- 困难难度采用 Top-K 剪枝 2-ply 极小极大搜索（Minimax）
"""

import random
from typing import Dict, List, Optional, Tuple

BOARD_SIZE = 10
DIRECTIONS: Tuple[Tuple[int, int], ...] = (
    (0, 1),   # 横向
    (1, 0),   # 纵向
    (1, 1),   # 主对角线
    (1, -1),  # 副对角线
)

VALID_DIFFICULTIES = ("easy", "normal", "hard")
DIFFICULTY_LABELS: Dict[str, str] = {
    "easy": "简单",
    "normal": "普通",
    "hard": "困难",
}

AI_ID_PREFIX = "ai:"


def normalize_difficulty(raw: Optional[str]) -> str:
    if not raw:
        return "normal"
    key = raw.strip().lower()
    if key in ("easy", "简单", "1"):
        return "easy"
    if key in ("hard", "困难", "3"):
        return "hard"
    return "normal"


def ai_user_id(difficulty: str) -> str:
    return f"{AI_ID_PREFIX}{normalize_difficulty(difficulty)}"


def is_ai_user(user_id: Optional[str]) -> bool:
    return isinstance(user_id, str) and user_id.startswith(AI_ID_PREFIX)


def ai_nickname(difficulty: str) -> str:
    diff = normalize_difficulty(difficulty)
    return f"AI ({DIFFICULTY_LABELS[diff]})"


def _in_bounds(r: int, c: int) -> bool:
    return 0 <= r < BOARD_SIZE and 0 <= c < BOARD_SIZE


def _board_to_arrays(
    board: List[List[Dict]],
    ai_id: str,
    opp_id: str,
) -> Tuple[List[int], List[int], int]:
    """将棋盘字典矩阵转为轻量整型一维数组（1=AI, -1=对手, 0=空），大幅加速 2-ply 搜索。"""
    occ = [0] * (BOARD_SIZE * BOARD_SIZE)
    col = [0] * (BOARD_SIZE * BOARD_SIZE)
    turn_count = 0
    for r in range(BOARD_SIZE):
        row_cells = board[r]
        base = r * BOARD_SIZE
        for c in range(BOARD_SIZE):
            cell = row_cells[c]
            o = cell["occupied"]
            if o == ai_id:
                occ[base + c] = 1
                turn_count += 1
            elif o == opp_id:
                occ[base + c] = -1
                turn_count += 1
            clr = cell["color"]
            if clr == ai_id:
                col[base + c] = 1
            elif clr == opp_id:
                col[base + c] = -1
    return occ, col, turn_count


def _score_diff(col: List[int], side: int) -> int:
    """返回 side 视角下的领地分差（己方领地 - 对方领地）。"""
    diff = 0
    for v in col:
        if v == side:
            diff += 1
        elif v == -side:
            diff -= 1
    return diff


def _find_three_centers(occ: List[int], side: int, r: int, c: int) -> List[Tuple[int, int]]:
    centers: List[Tuple[int, int]] = []
    seen = set()
    for dr, dc in DIRECTIONS:
        # 模式 1: (P) O O
        r1, c1 = r + dr, c + dc
        r2, c2 = r + 2 * dr, c + 2 * dc
        if _in_bounds(r2, c2) and occ[r1 * BOARD_SIZE + c1] == side and occ[r2 * BOARD_SIZE + c2] == side:
            pt = (r1, c1)
            if pt not in seen:
                seen.add(pt)
                centers.append(pt)

        # 模式 2: O (P) O
        ra, ca = r - dr, c - dc
        rb, cb = r + dr, c + dc
        if _in_bounds(ra, ca) and _in_bounds(rb, cb) and occ[ra * BOARD_SIZE + ca] == side and occ[rb * BOARD_SIZE + cb] == side:
            pt = (r, c)
            if pt not in seen:
                seen.add(pt)
                centers.append(pt)

        # 模式 3: O O (P)
        p1r, p1c = r - 2 * dr, c - 2 * dc
        p2r, p2c = r - dr, c - dc
        if _in_bounds(p1r, p1c) and occ[p1r * BOARD_SIZE + p1c] == side and occ[p2r * BOARD_SIZE + p2c] == side:
            pt = (p2r, p2c)
            if pt not in seen:
                seen.add(pt)
                centers.append(pt)
    return centers


def _simulate_place(
    occ: List[int],
    col: List[int],
    side: int,
    r: int,
    c: int,
) -> Tuple[List[int], List[int], int]:
    """在副本上模拟落子并染色，返回 (new_occ, new_col, immediate_net_swing)。"""
    new_occ = occ.copy()
    new_col = col.copy()
    new_occ[r * BOARD_SIZE + c] = side

    centers = _find_three_centers(new_occ, side, r, c)
    if not centers:
        return new_occ, new_col, 0

    swing = 0
    opp = -side
    for cr, cc in centers:
        r_min = cr - 1 if cr > 0 else 0
        r_max = cr + 1 if cr < BOARD_SIZE - 1 else BOARD_SIZE - 1
        c_min = cc - 1 if cc > 0 else 0
        c_max = cc + 1 if cc < BOARD_SIZE - 1 else BOARD_SIZE - 1
        for nr in range(r_min, r_max + 1):
            base = nr * BOARD_SIZE
            for nc in range(c_min, c_max + 1):
                idx = base + nc
                prev = new_col[idx]
                if prev != side:
                    swing += 2 if prev == opp else 1
                    new_col[idx] = side
    return new_occ, new_col, swing


def _estimate_opponent_immediate_swing(
    occ: List[int],
    col: List[int],
    opponent: int,
    r: int,
    c: int,
) -> int:
    """估算若对手落在空位 (r, c) 能获得的即时净分差收益。"""
    centers = _find_three_centers(occ, opponent, r, c)
    if not centers:
        return 0

    marked = set()
    for cr, cc in centers:
        r_min = cr - 1 if cr > 0 else 0
        r_max = cr + 1 if cr < BOARD_SIZE - 1 else BOARD_SIZE - 1
        c_min = cc - 1 if cc > 0 else 0
        c_max = cc + 1 if cc < BOARD_SIZE - 1 else BOARD_SIZE - 1
        for nr in range(r_min, r_max + 1):
            base = nr * BOARD_SIZE
            for nc in range(c_min, c_max + 1):
                marked.add(base + nc)

    my_side = -opponent
    gain = 0
    for idx in marked:
        t = col[idx]
        if t == 0:
            gain += 1
        elif t == my_side:
            gain += 2
    return gain


def _count_adjacent_line_potential(occ: List[int], side: int, r: int, c: int) -> int:
    """统计包含 (r, c) 的全部有效三格窗口中的二连/单子构型潜力。"""
    score = 0
    for dr, dc in DIRECTIONS:
        windows = (
            ((r, c), (r + dr, c + dc), (r + 2 * dr, c + 2 * dc)),
            ((r - dr, c - dc), (r, c), (r + dr, c + dc)),
            ((r - 2 * dr, c - 2 * dc), (r - dr, c - dc), (r, c)),
        )
        for p1, p2, p3 in windows:
            if not (_in_bounds(p1[0], p1[1]) and _in_bounds(p2[0], p2[1]) and _in_bounds(p3[0], p3[1])):
                continue
            own = 0
            empty = 0
            for pr, pc in (p1, p2, p3):
                v = occ[pr * BOARD_SIZE + pc]
                if v == side:
                    own += 1
                elif v == 0:
                    empty += 1
            if own == 2 and empty == 1:
                score += 2
            elif own == 1 and empty == 2:
                score += 1
    return score


def _would_form_three(occ: List[int], side: int, r: int, c: int) -> bool:
    for dr, dc in DIRECTIONS:
        r1, c1 = r + dr, c + dc
        r2, c2 = r + 2 * dr, c + 2 * dc
        if _in_bounds(r2, c2) and occ[r1 * BOARD_SIZE + c1] == side and occ[r2 * BOARD_SIZE + c2] == side:
            return True

        ra, ca = r - dr, c - dc
        rb, cb = r + dr, c + dc
        if _in_bounds(ra, ca) and _in_bounds(rb, cb) and occ[ra * BOARD_SIZE + ca] == side and occ[rb * BOARD_SIZE + cb] == side:
            return True

        p1r, p1c = r - 2 * dr, c - 2 * dc
        p2r, p2c = r - dr, c - dc
        if _in_bounds(p1r, p1c) and occ[p1r * BOARD_SIZE + p1c] == side and occ[p2r * BOARD_SIZE + p2c] == side:
            return True
    return False


def _static_board_eval(occ: List[int], col: List[int], ai_side: int) -> float:
    opp_side = -ai_side
    diff = _score_diff(col, ai_side)
    my_threats = 0
    opp_threats = 0
    for r in range(BOARD_SIZE):
        base = r * BOARD_SIZE
        for c in range(BOARD_SIZE):
            if occ[base + c] == 0:
                if _would_form_three(occ, ai_side, r, c):
                    my_threats += 1
                if _would_form_three(occ, opp_side, r, c):
                    opp_threats += 1
    return diff * 3.0 + (my_threats - opp_threats) * 1.4


def _terminal_score(col: List[int], ai_side: int) -> float:
    diff = _score_diff(col, ai_side)
    if diff > 0:
        return 10000.0 + diff
    if diff < 0:
        return -10000.0 + diff
    return 0.0


def _score_all_candidates(
    occ: List[int],
    col: List[int],
    turn_count: int,
    mover: int,
) -> List[Tuple[float, int, int]]:
    opponent = -mover
    progress = turn_count / 100.0
    immediate_weight = 2.6 + progress * 1.8
    block_weight = 1.9 + progress * 0.8
    pair_weight = 1.35 - progress * 0.6
    opp_pair_weight = 0.95 - progress * 0.4

    scored: List[Tuple[float, int, int]] = []
    for r in range(BOARD_SIZE):
        base = r * BOARD_SIZE
        for c in range(BOARD_SIZE):
            if occ[base + c] != 0:
                continue

            # 1. 己方即时净收益（新增领地 + 抢占对方领地）
            sim_occ, _, immediate_swing = _simulate_place(occ, col, mover, r, c)

            # 2. 防守价值：若对手落此格能获得的净收益
            block_value = _estimate_opponent_immediate_swing(occ, col, opponent, r, c)

            # 3. 潜在连线构型威胁与卡断价值
            my_pairs = _count_adjacent_line_potential(sim_occ, mover, r, c)
            opp_pairs_blocked = _count_adjacent_line_potential(occ, opponent, r, c)

            # 4. 中心偏好（内部九宫格可覆盖完整 9 格）
            dist_from_center = abs(r - 4.5) + abs(c - 4.5)
            center_bonus = (9.0 - dist_from_center) * 0.22

            total = (
                immediate_swing * immediate_weight
                + block_value * block_weight
                + my_pairs * pair_weight
                + opp_pairs_blocked * opp_pair_weight
                + center_bonus
            )
            scored.append((total, r, c))
    return scored


def _evaluate_opponent_best_reply(
    occ_after_ai: List[int],
    col_after_ai: List[int],
    turn_after_ai: int,
    ai_side: int,
) -> float:
    opp_side = -ai_side
    opp_candidates = _score_all_candidates(occ_after_ai, col_after_ai, turn_after_ai, opp_side)
    if not opp_candidates:
        return _static_board_eval(occ_after_ai, col_after_ai, ai_side)

    opp_candidates.sort(key=lambda x: x[0], reverse=True)
    reply_limit = min(len(opp_candidates), 8)
    worst_for_ai = float("inf")

    for _, r, c in opp_candidates[:reply_limit]:
        after_opp_occ, after_opp_col, _ = _simulate_place(occ_after_ai, col_after_ai, opp_side, r, c)
        if turn_after_ai + 1 >= BOARD_SIZE * BOARD_SIZE:
            val = _terminal_score(after_opp_col, ai_side)
        else:
            val = _static_board_eval(after_opp_occ, after_opp_col, ai_side)
        if val < worst_for_ai:
            worst_for_ai = val
    return worst_for_ai


def choose_move(
    board: List[List[Dict]],
    ai_id: str,
    opponent_id: str,
    difficulty: str = "normal",
    rng: Optional[random.Random] = None,
) -> Optional[Tuple[int, int]]:
    """
    为 AI 选择下一步落子坐标 (row, col)。

    Args:
        board: 10x10 棋盘状态（与 game_logic.init_board() 结构一致）
        ai_id: AI 玩家 ID
        opponent_id: 人类（或对手）玩家 ID
        difficulty: "easy" | "normal" | "hard"
        rng: 可选随机数生成器（用于可复现测试）

    Returns:
        (row, col)，若无合法空位返回 None
    """
    rand = rng if rng is not None else random
    diff = normalize_difficulty(difficulty)
    occ, col, turn_count = _board_to_arrays(board, ai_id, opponent_id)

    candidates = _score_all_candidates(occ, col, turn_count, 1)
    if not candidates:
        return None

    candidates.sort(key=lambda x: x[0], reverse=True)

    if diff == "easy":
        pool = min(len(candidates), 6)
        _, r, c = candidates[rand.randrange(pool)]
        return (r, c)

    if diff == "normal":
        best_score = candidates[0][0]
        near_best = [(r, c) for score, r, c in candidates if best_score - score <= 1.2]
        return rand.choice(near_best)

    # hard: 对前 14 个高潜候选做 2-ply 极小极大搜索
    top_k = min(len(candidates), 14)
    best_minimax = float("-inf")
    best_moves: List[Tuple[int, int]] = []

    for _, r, c in candidates[:top_k]:
        after_ai_occ, after_ai_col, _ = _simulate_place(occ, col, 1, r, c)
        if turn_count + 1 >= BOARD_SIZE * BOARD_SIZE:
            val = _terminal_score(after_ai_col, 1)
        else:
            val = _evaluate_opponent_best_reply(after_ai_occ, after_ai_col, turn_count + 1, 1)

        if val > best_minimax + 1e-6:
            best_minimax = val
            best_moves = [(r, c)]
        elif abs(val - best_minimax) <= 0.35:
            best_moves.append((r, c))

    return rand.choice(best_moves)
