"""
游戏核心逻辑模块
负责棋盘初始化、三连判定、染色计算等核心算法
"""

from typing import List, Dict, Tuple, Set, Optional

def init_board() -> List[List[Dict]]:
    """
    初始化 10x10 棋盘数据结构
    
    Returns:
        10x10 的二维列表,每个格子包含:
        - occupied: None 或 user_id(表示被哪个玩家占据)
        - color: None 或 user_id(表示被哪个玩家染色)
        - move_number: None 或整数(表示第几手落子,从1开始)
    """
    return [[{"occupied": None, "color": None, "move_number": None} for _ in range(10)] for _ in range(10)]

def check_three_in_line(
    board: List[List[Dict]], 
    player_id: str, 
    last_move: Tuple[int, int]
) -> Set[Tuple[int, int]]:
    """
    检测落子后形成的所有三连，并返回需要染色的格子集合
    
    算法说明：
    1. 对于刚落下的棋子，检查8个方向（横竖斜）
    2. 每个方向检查3种模式：
       - (P) O O  (当前棋子在最左/上)
       - O (P) O  (当前棋子在中间)
       - O O (P)  (当前棋子在最右/下)
    3. 找到所有三连的中心点
    4. 以每个中心点为核心，染色周围九宫格（3x3区域）
    
    Args:
        board: 当前棋盘状态
        player_id: 落子玩家的 ID
        last_move: 最后一步的坐标 (row, col)
    
    Returns:
        需要染色的格子坐标集合
    """
    r, c = last_move
    affected_nine_grids_centers = set()  # 存储所有三连的中心点
    
    # 定义8个方向：右、下、右下、右上、左、上、左上、左下
    # 前4个是主方向，后4个是对称方向（实际只需要前4个）
    directions = [
        (0, 1),   # 右 (横向)
        (1, 0),   # 下 (纵向)
        (1, 1),   # 右下 (主对角线)
        (1, -1),  # 右上 (副对角线)
    ]

    # 对每个方向检查三种三连模式
    for dr, dc in directions:
        # 模式 1: (P) O O - 当前棋子在三连的起始位置
        p1, p2, p3 = (r, c), (r + dr, c + dc), (r + 2 * dr, c + 2 * dc)
        if _check_line(board, player_id, p1, p2, p3):
            affected_nine_grids_centers.add(p2)  # p2 是中心点

        # 模式 2: O (P) O - 当前棋子在三连的中间位置
        p1, p2, p3 = (r - dr, c - dc), (r, c), (r + dr, c + dc)
        if _check_line(board, player_id, p1, p2, p3):
            affected_nine_grids_centers.add(p2)  # 当前位置是中心点

        # 模式 3: O O (P) - 当前棋子在三连的结束位置
        p1, p2, p3 = (r - 2 * dr, c - 2 * dc), (r - dr, c - dc), (r, c)
        if _check_line(board, player_id, p1, p2, p3):
            affected_nine_grids_centers.add(p2)  # p2 是中心点

    # 根据所有中心点，计算需要染色的格子集合
    cells_to_color = set()
    for center_r, center_c in affected_nine_grids_centers:
        # 遍历中心点周围的九宫格（3x3区域）
        for dr_nine in [-1, 0, 1]:
            for dc_nine in [-1, 0, 1]:
                nr, nc = center_r + dr_nine, center_c + dc_nine
                # 确保坐标在棋盘范围内
                if 0 <= nr < 10 and 0 <= nc < 10:
                    cells_to_color.add((nr, nc))
    
    return cells_to_color

def _check_line(
    board: List[List[Dict]], 
    player_id: str, 
    p1: Tuple[int, int], 
    p2: Tuple[int, int], 
    p3: Tuple[int, int]
) -> bool:
    """
    辅助函数：检查三个点是否构成有效的三连
    
    条件：
    1. 三个点都在棋盘范围内
    2. 三个点都被当前玩家占据
    
    Args:
        board: 棋盘状态
        player_id: 玩家 ID
        p1, p2, p3: 三个点的坐标
    
    Returns:
        是否构成有效三连
    """
    points = [p1, p2, p3]
    for r, c in points:
        # 检查坐标是否在界内
        if not (0 <= r < 10 and 0 <= c < 10):
            return False
        # 检查是否被当前玩家占据
        if board[r][c]["occupied"] != player_id:
            return False
    return True

def apply_color(
    board: List[List[Dict]], 
    player_id: str, 
    positions: Set[Tuple[int, int]]
) -> None:
    """
    对指定位置进行染色
    
    核心规则（重要）：
    1. 染色只改变 board[r][c]["color"] 属性
    2. 不会改变 board[r][c]["occupied"] 属性（棋子永远不变）
    3. 染色可以覆盖任何格子：
       - 空格子：染成己方颜色
       - 己方棋子所在格子：染成己方颜色（背景）
       - 对方棋子所在格子：也染成己方颜色（背景），但棋子本身不变
       - 对方颜色的格子：覆盖成己方颜色
    4. 视觉效果：
       - 棋子通过 CSS ::before 显示，永远不变
       - 染色只影响背景色
       - 最终可以看到"对方棋子显示在己方染色背景上"的效果
    
    Args:
        board: 棋盘状态
        player_id: 执行染色的玩家 ID
        positions: 需要染色的格子坐标集合
    """
    for r, c in positions:
        # 只修改 color 属性，不修改 occupied 属性
        # 这确保了棋子永远不会改变，只有背景色改变
        board[r][c]["color"] = player_id

def calculate_score(
    board: List[List[Dict]], 
    player1_id: str, 
    player2_id: str
) -> Dict[str, int]:
    """
    计算双方的染色面积得分
    
    Args:
        board: 当前棋盘状态
        player1_id: 玩家1的 ID
        player2_id: 玩家2的 ID
    
    Returns:
        字典，格式: {player_id: score}
    """
    scores = {player1_id: 0, player2_id: 0}
    
    # 遍历整个棋盘统计染色格子数量
    for r in range(10):
        for c in range(10):
            cell_color = board[r][c]["color"]
            if cell_color == player1_id:
                scores[player1_id] += 1
            elif cell_color == player2_id:
                scores[player2_id] += 1
    
    return scores

def is_board_full(board: List[List[Dict]]) -> bool:
    """
    检查棋盘是否已满（所有格子都被占据）
    
    Args:
        board: 棋盘状态
    
    Returns:
        是否已满
    """
    for r in range(10):
        for c in range(10):
            if board[r][c]["occupied"] is None:
                return False
    return True

def determine_winner(
    scores: Dict[str, int], 
    player1_id: str, 
    player2_id: str
) -> Optional[str]:
    """
    根据得分判定胜者
    
    Args:
        scores: 双方得分字典
        player1_id: 玩家1的 ID
        player2_id: 玩家2的 ID
    
    Returns:
        获胜者的 user_id，平局返回 None
    """
    if scores[player1_id] > scores[player2_id]:
        return player1_id
    elif scores[player2_id] > scores[player1_id]:
        return player2_id
    else:
        return None  # 平局