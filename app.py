"""
Flask 主应用
负责路由、API接口、全局状态管理
"""

from flask import Flask, request, jsonify, render_template, make_response
import uuid
import time
import threading
from typing import Dict, Optional
from game_logic import (
    init_board, 
    check_three_in_line, 
    apply_color, 
    calculate_score,
    is_board_full,
    determine_winner
)
from ai import (
    ai_nickname,
    ai_user_id,
    choose_move as ai_choose_move,
    is_ai_user,
    normalize_difficulty,
)

app = Flask(__name__)
app.config['JSON_AS_ASCII'] = False  # 支持中文JSON响应

# ============ 全局数据存储 ============
# 用户数据：{ user_id: nickname }
USERS: Dict[str, str] = {}

# 昵称反查：{ nickname: user_id }（用于简单的跨设备"登录"）
NICKNAME_MAP: Dict[str, str] = {}

# 房间数据：{ room_id: game_state }
GAMES: Dict[str, dict] = {}

# 线程锁（保护全局数据的并发访问）
data_lock = threading.Lock()

# ============ 辅助函数 ============

def generate_room_id() -> str:
    """生成4位数字房间号"""
    while True:
        room_id = str(uuid.uuid4().int)[:4]
        if room_id not in GAMES:
            return room_id

def get_user_id_from_cookie() -> Optional[str]:
    """从 Cookie 中获取 user_id"""
    return request.cookies.get('game_user_id')

def get_display_name(user_id: Optional[str]) -> str:
    """获取用户或内置 AI 的展示名称"""
    if user_id is None:
        return "平局"
    if is_ai_user(user_id):
        diff = user_id.split(":", 1)[1]
        return ai_nickname(diff)
    return USERS.get(user_id, "未知玩家")


def _apply_move_locked(room_id: str, game: dict, player_id: str, row: int, col: int) -> None:
    """在持有 data_lock 的前提下执行落子、三连染色与终局判定。"""
    game["board"][row][col]["occupied"] = player_id
    game["board"][row][col]["move_number"] = game["turn_count"] + 1

    cells_to_color = check_three_in_line(game["board"], player_id, (row, col))
    if cells_to_color:
        print(f"[落子] {get_display_name(player_id)} 在 ({row},{col}) 形成三连")
        print(f"[染色] 准备染色 {len(cells_to_color)} 格: {cells_to_color}")
        apply_color(game["board"], player_id, cells_to_color)

    game["turn_count"] += 1
    game["current_player_idx"] = 1 - game["current_player_idx"]
    game["last_update"] = time.time()

    if is_board_full(game["board"]):
        game["game_over"] = True
        game["ai_thinking"] = False
        scores = calculate_score(
            game["board"],
            game["players"][0],
            game["players"][1]
        )
        game["winner"] = determine_winner(
            scores,
            game["players"][0],
            game["players"][1]
        )
        print(f"[游戏结束] 房间 {room_id}，获胜者: {get_display_name(game['winner'])}")


def _schedule_ai_move(room_id: str, delay_seconds: float = 0.45) -> None:
    """在后台线程中非阻塞地执行 AI 思考并落子。"""
    def worker():
        if delay_seconds > 0:
            time.sleep(delay_seconds)

        with data_lock:
            game = GAMES.get(room_id)
            if not game or game["game_over"] or not game.get("is_ai_game"):
                return
            ai_id = game.get("ai_id")
            if game["players"][game["current_player_idx"]] != ai_id:
                game["ai_thinking"] = False
                return
            opp_id = game["players"][1 - game["current_player_idx"]]
            difficulty = game.get("ai_difficulty", "normal")
            expected_turn = game["turn_count"]
            board_snapshot = [[cell.copy() for cell in row] for row in game["board"]]

        move = ai_choose_move(board_snapshot, ai_id, opp_id, difficulty)

        with data_lock:
            game = GAMES.get(room_id)
            if not game:
                return
            game["ai_thinking"] = False
            if (
                game["game_over"]
                or not game.get("is_ai_game")
                or game["turn_count"] != expected_turn
                or game["players"][game["current_player_idx"]] != ai_id
                or move is None
            ):
                return
            r, c = move
            if game["board"][r][c]["occupied"] is not None:
                return
            _apply_move_locked(room_id, game, ai_id, r, c)

    threading.Thread(target=worker, daemon=True).start()


def create_game_state(creator_id: str) -> dict:
    """
    创建新游戏状态
    
    Args:
        creator_id: 房间创建者的 user_id
    
    Returns:
        游戏状态字典
    """
    return {
        "board": init_board(),
        "players": [creator_id],  # 创建者自动成为玩家1（黑棋）
        "current_player_idx": 0,  # 黑棋先手
        "started": False,  # 等待第二名玩家加入
        "game_over": False,
        "winner": None,
        "turn_count": 0,
        "last_update": time.time(),
        "resigned_player": None,  # 认输的玩家ID
        "is_ai_game": False,
        "ai_difficulty": None,
        "ai_id": None,
        "ai_thinking": False,
    }

def cleanup_old_rooms():
    """
    清理超过1小时未活动的房间
    后台线程定期调用
    """
    current_time = time.time()
    timeout = 3600  # 1小时
    
    with data_lock:
        rooms_to_delete = []
        for room_id, game in GAMES.items():
            if current_time - game["last_update"] > timeout:
                rooms_to_delete.append(room_id)
        
        for room_id in rooms_to_delete:
            del GAMES[room_id]
            print(f"[清理] 删除过期房间: {room_id}")

# ============ 路由：页面 ============

@app.route('/')
def index():
    """渲染主页"""
    return render_template('index.html')

# ============ API：用户认证 ============

@app.route('/api/login', methods=['POST'])
def login():
    """
    用户登录/注册接口
    
    Request Body:
        { "nickname": "张三" }
    
    Response:
        { "user_id": "xxx", "nickname": "张三" }
        同时设置 Cookie: game_user_id
    """
    data = request.get_json()
    nickname = data.get('nickname', '').strip()
    
    if not nickname:
        return jsonify({"success": False, "msg": "昵称不能为空"}), 400
    
    with data_lock:
        # 检查昵称是否已存在（允许跨设备简单"登录"）
        if nickname in NICKNAME_MAP:
            user_id = NICKNAME_MAP[nickname]
            print(f"[登录] 用户恢复身份: {nickname} -> {user_id}")
        else:
            # 新用户，生成 UUID
            user_id = str(uuid.uuid4())
            USERS[user_id] = nickname
            NICKNAME_MAP[nickname] = user_id
            print(f"[注册] 新用户: {nickname} -> {user_id}")
    
    # 设置 Cookie
    resp = make_response(jsonify({
        "success": True,
        "user_id": user_id,
        "nickname": nickname
    }))
    resp.set_cookie('game_user_id', user_id, max_age=30*24*60*60)  # 30天过期
    
    return resp

# ============ API：房间管理 ============

@app.route('/api/room/create', methods=['POST'])
def create_room():
    """
    创建房间
    
    Response:
        { "success": true, "room_id": "1234", "role": "player1" }
    """
    user_id = get_user_id_from_cookie()
    
    if not user_id or user_id not in USERS:
        return jsonify({"success": False, "msg": "请先登录"}), 401
    
    with data_lock:
        room_id = generate_room_id()
        GAMES[room_id] = create_game_state(user_id)
        print(f"[房间] 创建房间 {room_id}，创建者: {USERS[user_id]}")
    
    return jsonify({
        "success": True,
        "room_id": room_id,
        "role": "player1"
    })


@app.route('/api/room/create-ai', methods=['POST'])
def create_ai_room():
    """
    创建人机对战房间（立即开局）

    Request Body:
        { "difficulty": "easy" | "normal" | "hard", "player_side": "black" | "white" }
    """
    user_id = get_user_id_from_cookie()

    if not user_id or user_id not in USERS:
        return jsonify({"success": False, "msg": "请先登录"}), 401

    data = request.get_json(silent=True) or {}
    difficulty = normalize_difficulty(data.get("difficulty", "normal"))
    player_side = (data.get("player_side") or "black").strip().lower()
    if player_side not in ("black", "white"):
        player_side = "black"

    ai_id = ai_user_id(difficulty)
    should_ai_move_first = (player_side == "white")

    with data_lock:
        room_id = generate_room_id()
        game = create_game_state(user_id)
        game["players"] = [ai_id, user_id] if should_ai_move_first else [user_id, ai_id]
        game["started"] = True
        game["is_ai_game"] = True
        game["ai_difficulty"] = difficulty
        game["ai_id"] = ai_id
        game["ai_thinking"] = should_ai_move_first
        game["last_update"] = time.time()
        GAMES[room_id] = game
        print(f"[人机] 创建房间 {room_id}，玩家: {USERS[user_id]} ({player_side}) vs {ai_nickname(difficulty)}")

    if should_ai_move_first:
        _schedule_ai_move(room_id)

    return jsonify({
        "success": True,
        "room_id": room_id,
        "role": "player2" if should_ai_move_first else "player1",
        "difficulty": difficulty,
    })

@app.route('/api/room/join', methods=['POST'])
def join_room():
    """
    加入房间
    
    Request Body:
        { "room_id": "1234" }
    
    Response:
        { "success": true, "role": "player2", "rejoined": false }
    """
    user_id = get_user_id_from_cookie()
    
    if not user_id or user_id not in USERS:
        return jsonify({"success": False, "msg": "请先登录"}), 401
    
    data = request.get_json()
    room_id = data.get('room_id', '').strip()
    
    if not room_id:
        return jsonify({"success": False, "msg": "房间号不能为空"}), 400
    
    with data_lock:
        if room_id not in GAMES:
            return jsonify({"success": False, "msg": "房间不存在"}), 404
        
        game = GAMES[room_id]
        
        # 检查是否已在房间中（允许重新加入）
        if user_id in game["players"]:
            player_index = game["players"].index(user_id)
            role = "player1" if player_index == 0 else "player2"
            print(f"[房间] {USERS[user_id]} 重新加入房间 {room_id} (角色: {role})")
            return jsonify({
                "success": True,
                "role": role,
                "rejoined": True
            })
        
        # 检查房间是否已满
        if len(game["players"]) >= 2:
            return jsonify({"success": False, "msg": "房间已满"}), 400
        
        # 加入房间
        game["players"].append(user_id)
        game["started"] = True
        game["last_update"] = time.time()
        print(f"[房间] {USERS[user_id]} 加入房间 {room_id}")
    
    return jsonify({
        "success": True,
        "role": "player2",
        "rejoined": False
    })

# ============ API：游戏交互 ============

@app.route('/api/game/<room_id>', methods=['GET'])
def get_game_state(room_id: str):
    """
    获取游戏状态（轮询接口）
    
    Response:
        {
            "board": [[...]],
            "current_turn": "user_id_xxx",
            "status": "waiting" | "playing" | "finished",
            "scores": {"user_id_1": 10, "user_id_2": 5},
            "players": ["user_id_1", "user_id_2"],
            "nicknames": {"user_id_1": "张三", "user_id_2": "李四"},
            "winner": null | "user_id_xxx",
            "turn_count": 5
        }
    """
    with data_lock:
        if room_id not in GAMES:
            return jsonify({"success": False, "msg": "房间不存在"}), 404
        
        game = GAMES[room_id]
        
        # 确定当前状态
        if game["game_over"]:
            status = "finished"
        elif not game["started"]:
            status = "waiting"
        else:
            status = "playing"
        
        # 当前回合玩家
        current_turn = None
        if status == "playing":
            current_turn = game["players"][game["current_player_idx"]]
        
        # 计算得分
        scores = {}
        if len(game["players"]) == 2:
            scores = calculate_score(
                game["board"],
                game["players"][0],
                game["players"][1]
            )
        
        # 构建昵称映射（包含观众与 AI）
        all_user_ids = game["players"] + game.get("spectators", [])
        nicknames = {uid: get_display_name(uid) for uid in all_user_ids}

    return jsonify({
        "success": True,
        "board": game["board"],
        "current_turn": current_turn,
        "status": status,
        "scores": scores,
        "players": game["players"],
        "nicknames": nicknames,
        "winner": game["winner"],
        "turn_count": game["turn_count"],
        "resigned_player": game.get("resigned_player"),
        "spectators": game.get("spectators", []),
        "is_ai_game": game.get("is_ai_game", False),
        "ai_difficulty": game.get("ai_difficulty"),
        "ai_thinking": game.get("ai_thinking", False),
    })

@app.route('/api/game/<room_id>/move', methods=['POST'])
def make_move(room_id: str):
    """
    落子接口
    
    Request Body:
        { "row": 3, "col": 4 }
    
    Response:
        { "success": true, "msg": "落子成功" }
    """
    user_id = get_user_id_from_cookie()
    
    if not user_id or user_id not in USERS:
        return jsonify({"success": False, "msg": "请先登录"}), 401
    
    data = request.get_json()
    row = data.get('row')
    col = data.get('col')
    
    # 参数校验
    if row is None or col is None:
        return jsonify({"success": False, "msg": "缺少坐标参数"}), 400
    
    if not (0 <= row < 10 and 0 <= col < 10):
        return jsonify({"success": False, "msg": "坐标超出范围"}), 400
    
    with data_lock:
        if room_id not in GAMES:
            return jsonify({"success": False, "msg": "房间不存在"}), 404
        
        game = GAMES[room_id]
        
        # 游戏状态检查
        if not game["started"]:
            return jsonify({"success": False, "msg": "等待对手加入"}), 400
        
        if game["game_over"]:
            return jsonify({"success": False, "msg": "游戏已结束"}), 400
        
        # 回合检查
        current_player = game["players"][game["current_player_idx"]]
        if user_id != current_player:
            return jsonify({"success": False, "msg": "还没轮到你"}), 400
        
        # 位置检查
        if game["board"][row][col]["occupied"] is not None:
            return jsonify({"success": False, "msg": "该位置已被占据"}), 400

        # 执行落子与染色
        _apply_move_locked(room_id, game, user_id, row, col)

        trigger_ai = (
            not game["game_over"]
            and game.get("is_ai_game")
            and game["players"][game["current_player_idx"]] == game.get("ai_id")
        )
        if trigger_ai:
            game["ai_thinking"] = True

    if trigger_ai:
        _schedule_ai_move(room_id)
    
    return jsonify({"success": True, "msg": "落子成功"})

@app.route('/api/game/<room_id>/resign', methods=['POST'])
def resign(room_id: str):
    """
    认输接口
    
    Response:
        { "success": true, "msg": "认输成功" }
    """
    user_id = get_user_id_from_cookie()
    
    if not user_id or user_id not in USERS:
        return jsonify({"success": False, "msg": "请先登录"}), 401
    
    with data_lock:
        if room_id not in GAMES:
            return jsonify({"success": False, "msg": "房间不存在"}), 404
        
        game = GAMES[room_id]
        
        if user_id not in game["players"]:
            return jsonify({"success": False, "msg": "你不在该房间中"}), 400
        
        if game["game_over"]:
            return jsonify({"success": False, "msg": "游戏已结束"}), 400
        
        # 设置认输
        game["game_over"] = True
        game["ai_thinking"] = False
        game["resigned_player"] = user_id
        
        # 对手获胜
        opponent_id = game["players"][0] if user_id == game["players"][1] else game["players"][1]
        game["winner"] = opponent_id
        game["last_update"] = time.time()
        
        print(f"[认输] {USERS[user_id]} 在房间 {room_id} 中认输")
    
    return jsonify({"success": True, "msg": "认输成功"})

@app.route('/api/user/active-game', methods=['GET'])
def get_active_game():
    """
    获取当前用户的活跃游戏房间
    
    用于重新登录时自动恢复游戏
    
    Response:
        { 
            "success": true, 
            "room_id": "1234", 
            "role": "player1",
            "status": "playing"
        }
        或
        { "success": false, "msg": "无活跃游戏" }
    """
    user_id = get_user_id_from_cookie()
    
    if not user_id or user_id not in USERS:
        return jsonify({"success": False, "msg": "请先登录"}), 401
    
    with data_lock:
        # 查找用户所在的活跃房间
        for room_id, game in GAMES.items():
            if user_id in game["players"] and not game["game_over"]:
                player_index = game["players"].index(user_id)
                role = "player1" if player_index == 0 else "player2"
                
                # 确定状态
                if game["started"]:
                    status = "playing"
                else:
                    status = "waiting"
                
                return jsonify({
                    "success": True,
                    "room_id": room_id,
                    "role": role,
                    "status": status
                })
            # 检查是否是观众
            elif user_id in game.get("spectators", []) and not game["game_over"]:
                return jsonify({
                    "success": True,
                    "room_id": room_id,
                    "role": "spectator",
                    "status": "playing" if game["started"] else "waiting"
                })
    
    return jsonify({"success": False, "msg": "无活跃游戏"})

@app.route('/api/room/spectate', methods=['POST'])
def spectate_room():
    """
    旁观房间（观众模式）
    
    Request Body:
        { "room_id": "1234" }
    
    Response:
        { "success": true, "role": "spectator" }
    """
    user_id = get_user_id_from_cookie()
    
    if not user_id or user_id not in USERS:
        return jsonify({"success": False, "msg": "请先登录"}), 401
    
    data = request.get_json()
    room_id = data.get('room_id', '').strip()
    
    if not room_id:
        return jsonify({"success": False, "msg": "房间号不能为空"}), 400
    
    with data_lock:
        if room_id not in GAMES:
            return jsonify({"success": False, "msg": "房间不存在"}), 404
        
        game = GAMES[room_id]
        
        # 初始化观众列表（如果不存在）
        if "spectators" not in game:
            game["spectators"] = []
        
        # 检查是否已经是观众
        if user_id in game["spectators"]:
            print(f"[旁观] {USERS[user_id]} 重新加入旁观 {room_id}")
            return jsonify({
                "success": True,
                "role": "spectator",
                "rejoined": True
            })
        
        # 检查是否已经是玩家
        if user_id in game["players"]:
            return jsonify({"success": False, "msg": "你已经是该房间的玩家"}), 400
        
        # 加入观众列表
        game["spectators"].append(user_id)
        print(f"[旁观] {USERS[user_id]} 加入旁观房间 {room_id}")
    
    return jsonify({
        "success": True,
        "role": "spectator",
        "rejoined": False
    })
# ============ 后台清理线程 ============

def background_cleanup():
    """后台定期清理过期房间"""
    while True:
        time.sleep(600)  # 每10分钟清理一次
        cleanup_old_rooms()

# 启动后台线程
cleanup_thread = threading.Thread(target=background_cleanup, daemon=True)
cleanup_thread.start()

# ============ 启动应用 ============

if __name__ == '__main__':
    print("=" * 50)
    print("合群之落 Web版 服务器启动")
    print("访问地址: http://localhost:5000")
    print("=" * 50)
    app.run(debug=True, host='0.0.0.0', port=5000)