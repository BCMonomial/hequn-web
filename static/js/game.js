/**
 * 合群之落 - 前端游戏逻辑
 * 负责页面交互、状态轮询、棋盘渲染
 */

// ============ 全局状态 ============
let myUserId = null;          // 当前用户ID
let myNickname = null;        // 当前用户昵称
let currentRoomId = null;     // 当前房间ID
let myPlayerIndex = null;     // 我是 player1(0) 还是 player2(1)，观众为 null
let myRole = null;            // 我的角色: "player1" | "player2" | "spectator"
let gameState = null;         // 最新的游戏状态
let pollingInterval = null;   // 轮询定时器

// ============ 工具函数 ============

/**
 * 显示消息提示
 */
function showMessage(text, type = 'info') {
    const msg = document.getElementById('message');
    msg.textContent = text;
    msg.className = 'message show ' + type;
    setTimeout(() => {
        msg.classList.remove('show');
    }, 3000);
}

/**
 * 页面切换
 */
function showPage(pageId) {
    document.querySelectorAll('.page').forEach(p => p.classList.remove('active'));
    document.getElementById(pageId).classList.add('active');
}

/**
 * 显示模态框
 */
function showModal(modalId) {
    document.getElementById(modalId).classList.add('show');
}

/**
 * 隐藏模态框
 */
function hideModal(modalId) {
    document.getElementById(modalId).classList.remove('show');
}

/**
 * 获取 Cookie
 */
function getCookie(name) {
    const value = `; ${document.cookie}`;
    const parts = value.split(`; ${name}=`);
    if (parts.length === 2) return parts.pop().split(';').shift();
    return null;
}

// ============ 初始化逻辑 ============

/**
 * 页面加载时的初始化
 */
window.onload = function() {
    // 默认显示大厅页面
    showPage('lobby-page');
    
    // 检查是否有 Cookie
    const userId = getCookie('game_user_id');
    
    if (userId) {
        // 有 Cookie，尝试恢复身份
        myUserId = userId;
        updateLoginStatus('正在验证身份...', false);
        
        // 检查是否有活跃的游戏
        fetch('/api/user/active-game')
        .then(res => res.json())
        .then(data => {
            if (data.success) {
                // 找到活跃游戏，自动恢复
                currentRoomId = data.room_id;
                myRole = data.role;
                myPlayerIndex = data.role === "player1" ? 0 : (data.role === "player2" ? 1 : null);

                updateLoginStatus('已登录 - 正在恢复游戏...', true);
                
                if (data.status === 'waiting') {
                    // 在等待页面
                    document.getElementById('room-id-display').textContent = `房间号: ${data.room_id}`;
                    showPage('waiting-page');
                } else {
                    // 在游戏中
                    showPage('game-page');
                }
                
                startPolling();
                showMessage('已重新连接到游戏', 'success');
            } else {
                // 没有活跃游戏，正常显示大厅
                updateLoginStatus('已登录', true);
                showPage('lobby-page');
            }
        })
        .catch(err => {
            console.error('恢复游戏失败:', err);
            updateLoginStatus('请输入昵称登录', false);
            showPage('lobby-page');
        });
    } else {
        // 无 Cookie，显示未登录状态
        updateLoginStatus('请输入昵称登录', false);
        showPage('lobby-page');
    }
};


/**
 * 更新登录状态显示
 */
function updateLoginStatus(text, isLoggedIn) {
    const statusDiv = document.getElementById('login-status');
    statusDiv.textContent = text;
    statusDiv.className = 'login-status ' + (isLoggedIn ? 'logged-in' : 'not-logged-in');
}

// ============ 用户认证 ============

/**
 * 提交昵称登录
 */
/**
 * 提交昵称登录
 */
function submitNickname() {
    const nicknameInput = document.getElementById('nickname-input');
    const nickname = nicknameInput.value.trim();
    
    if (!nickname) {
        showMessage('请输入昵称', 'error');
        updateLoginStatus('请输入昵称登录', false);
        return;
    }
    
    // 更新按钮状态
    const loginBtn = document.getElementById('login-btn');
    loginBtn.disabled = true;
    loginBtn.textContent = '登录中...';
    
    fetch('/api/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ nickname: nickname })
    })
    .then(res => res.json())
    .then(data => {
        if (data.success) {
            myUserId = data.user_id;
            myNickname = data.nickname;
            
            // 更新UI
            updateLoginStatus(`已登录：${nickname}`, true);
            nicknameInput.value = nickname;
            loginBtn.textContent = '重新登录';
            loginBtn.disabled = false;
            
            showMessage(`欢迎，${nickname}！`, 'success');
            
            // 确保在大厅页面
            if (!document.getElementById('lobby-page').classList.contains('active')) {
                showPage('lobby-page');
            }
        } else {
            showMessage(data.msg, 'error');
            updateLoginStatus('登录失败，请重试', false);
            loginBtn.textContent = '登录';
            loginBtn.disabled = false;
        }
    })
    .catch(err => {
        console.error('登录失败:', err);
        showMessage('登录失败，请重试', 'error');
        updateLoginStatus('登录失败，请重试', false);
        loginBtn.textContent = '登录';
        loginBtn.disabled = false;
    });
}

// 支持回车键提交
document.getElementById('nickname-input')?.addEventListener('keypress', function(e) {
    if (e.key === 'Enter') {
        submitNickname();
    }
});

// ============ 房间管理 ============

/**
 * 创建房间
 */
function createRoom() {
    // 检查是否已登录
    if (!myUserId) {
        showMessage('请先登录', 'error');
        document.getElementById('nickname-input').focus();
        return;
    }
    
    fetch('/api/room/create', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' }
    })
    .then(res => res.json())
    .then(data => {
        if (data.success) {
            currentRoomId = data.room_id;
            myRole = "player1";
            myPlayerIndex = 0; // 创建者是 player1
            
            // 显示房间号并等待
            document.getElementById('room-id-display').textContent = `房间号: ${data.room_id}`;
            showPage('waiting-page');
            
            // 开始轮询等待对手
            startPolling();
        } else {
            showMessage(data.msg, 'error');
            
            // 如果是未登录错误，提示用户
            if (data.msg.includes('登录')) {
                updateLoginStatus('登录已失效，请重新登录', false);
                document.getElementById('nickname-input').focus();
            }
        }
    })
    .catch(err => {
        console.error('创建房间失败:', err);
        showMessage('创建房间失败', 'error');
    });
}

/**
 * 显示加入房间输入框
 */
function showJoinRoomInput() {
    showModal('join-room-modal');
}

/**
 * 加入房间
 */
function joinRoom() {
    // 检查是否已登录
    if (!myUserId) {
        showMessage('请先登录', 'error');
        hideModal('join-room-modal');
        document.getElementById('nickname-input').focus();
        return;
    }
    
    const roomIdInput = document.getElementById('room-id-input');
    const roomId = roomIdInput.value.trim();
    
    if (!roomId) {
        showMessage('请输入房间号', 'error');
        return;
    }
    
    fetch('/api/room/join', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ room_id: roomId })
    })
    .then(res => res.json())
    .then(data => {
        if (data.success) {
            currentRoomId = roomId;
            
            // 根据返回的角色确定自己的玩家索引
            myRole = data.role;
            myPlayerIndex = data.role === "player1" ? 0 : 1;
            hideModal('join-room-modal');
            
            // 如果是重新加入，显示提示
            if (data.rejoined) {
                showMessage('重新连接到游戏', 'success');
            }
            
            // 直接进入游戏页面
            showPage('game-page');
            startPolling();
        } else {
            showMessage(data.msg, 'error');
            
            // 如果是未登录错误，提示用户
            if (data.msg.includes('登录')) {
                hideModal('join-room-modal');
                updateLoginStatus('登录已失效，请重新登录', false);
                document.getElementById('nickname-input').focus();
            }
        }
    })
    .catch(err => {
        console.error('加入房间失败:', err);
        showMessage('加入房间失败', 'error');
    });
}

// 支持回车键加入
document.getElementById('room-id-input')?.addEventListener('keypress', function(e) {
    if (e.key === 'Enter') {
        joinRoom();
    }
});

/**
 * 显示人机对战设置模态框
 */
function showAiGameModal() {
    if (!myUserId) {
        showMessage('请先登录', 'error');
        document.getElementById('nickname-input').focus();
        return;
    }
    showModal('ai-game-modal');
}

/**
 * 创建人机对战房间并立即开局
 */
function startAiGame() {
    if (!myUserId) {
        showMessage('请先登录', 'error');
        hideModal('ai-game-modal');
        document.getElementById('nickname-input').focus();
        return;
    }

    const diffEl = document.querySelector('input[name="ai-difficulty"]:checked');
    const sideEl = document.querySelector('input[name="ai-side"]:checked');
    const difficulty = diffEl ? diffEl.value : 'normal';
    const playerSide = sideEl ? sideEl.value : 'black';

    fetch('/api/room/create-ai', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ difficulty: difficulty, player_side: playerSide })
    })
    .then(res => res.json())
    .then(data => {
        if (data.success) {
            currentRoomId = data.room_id;
            myRole = data.role;
            myPlayerIndex = data.role === 'player1' ? 0 : 1;
            hideModal('ai-game-modal');
            showPage('game-page');
            startPolling();
            showMessage('人机对局开始！', 'success');
        } else {
            showMessage(data.msg, 'error');
            if (data.msg && data.msg.includes('登录')) {
                hideModal('ai-game-modal');
                updateLoginStatus('登录已失效，请重新登录', false);
                document.getElementById('nickname-input').focus();
            }
        }
    })
    .catch(err => {
        console.error('创建人机对局失败:', err);
        showMessage('创建人机对局失败', 'error');
    });
}

/**
 * 显示旁观房间输入框
 */
function showSpectateRoomInput() {
    showModal('spectate-room-modal');
}

/**
 * 旁观房间
 */
function spectateRoom() {
    // 检查是否已登录
    if (!myUserId) {
        showMessage('请先登录', 'error');
        hideModal('spectate-room-modal');
        document.getElementById('nickname-input').focus();
        return;
    }
    
    const roomIdInput = document.getElementById('spectate-room-id-input');
    const roomId = roomIdInput.value.trim();
    
    if (!roomId) {
        showMessage('请输入房间号', 'error');
        return;
    }
    
    fetch('/api/room/spectate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ room_id: roomId })
    })
    .then(res => res.json())
    .then(data => {
        if (data.success) {
            currentRoomId = roomId;
            myRole = "spectator";
            myPlayerIndex = null;  // 观众没有玩家索引
            
            hideModal('spectate-room-modal');
            
            if (data.rejoined) {
                showMessage('重新连接到旁观', 'success');
            } else {
                showMessage('进入旁观模式', 'success');
            }
            
            // 进入游戏页面
            showPage('game-page');
            startPolling();
        } else {
            showMessage(data.msg, 'error');
            
            if (data.msg.includes('登录')) {
                hideModal('spectate-room-modal');
                updateLoginStatus('登录已失效，请重新登录', false);
                document.getElementById('nickname-input').focus();
            }
        }
    })
    .catch(err => {
        console.error('旁观失败:', err);
        showMessage('旁观失败', 'error');
    });
}

// 支持回车键旁观
document.getElementById('spectate-room-id-input')?.addEventListener('keypress', function(e) {
    if (e.key === 'Enter') {
        spectateRoom();
    }
});

// ============ 游戏逻辑 ============

/**
 * 开始轮询游戏状态
 */
function startPolling() {
    // 立即获取一次
    updateGameState();
    
    // 每秒轮询一次
    if (pollingInterval) {
        clearInterval(pollingInterval);
    }
    pollingInterval = setInterval(updateGameState, 1000);
}

/**
 * 停止轮询
 */
function stopPolling() {
    if (pollingInterval) {
        clearInterval(pollingInterval);
        pollingInterval = null;
    }
}

/**
 * 更新游戏状态（轮询）
 */
function updateGameState() {
    if (!currentRoomId) return;
    
    fetch(`/api/game/${currentRoomId}`)
        .then(res => res.json())
        .then(data => {
            if (data.success) {
                gameState = data;
                handleGameState(data);
            }
        })
        .catch(err => {
            console.error('获取游戏状态失败:', err);
        });
}

/**
 * 处理游戏状态更新
 */
function handleGameState(state) {
    // 如果在等待页面且游戏已开始，切换到游戏页面
    if (state.status === 'playing' && document.getElementById('waiting-page').classList.contains('active')) {
        showPage('game-page');
    }
    
    // 更新UI
    if (state.status === 'playing' || state.status === 'finished') {
        updateGameUI(state);
    }
    
    // 游戏结束处理
    if (state.status === 'finished') {
        stopPolling();
        showGameResult(state);
    }
}

/**
 * 更新游戏界面
 */
function updateGameUI(state) {
    const { players, nicknames, scores, current_turn, board } = state;
    
    // 更新玩家信息
    const player1Name = document.getElementById('player1-name');
    const player2Name = document.getElementById('player2-name');
    const player1Score = document.getElementById('player1-score');
    const player2Score = document.getElementById('player2-score');
    
    if (players.length >= 2) {
        player1Name.textContent = nicknames[players[0]] || '玩家1';
        player2Name.textContent = nicknames[players[1]] || '玩家2';
        player1Score.textContent = scores[players[0]] || 0;
        player2Score.textContent = scores[players[1]] || 0;
    }
    
    // 更新回合提示
    const turnIndicator = document.getElementById('turn-indicator');
    if (current_turn) {
        const isMyTurn = current_turn === myUserId;
        const currentPlayerNick = nicknames[current_turn];
        
        // 观众模式特殊显示
        if (myRole === 'spectator') {
            turnIndicator.innerHTML = `<span style="color: #3498db;">旁观模式</span> - 轮到 ${currentPlayerNick}`;
        } else if (isMyTurn) {
            turnIndicator.innerHTML = `<span class="current-turn">轮到你了！</span>`;
        } else if (state.ai_thinking) {
            turnIndicator.innerHTML = `<span class="ai-thinking">${currentPlayerNick} 正在思考...</span>`;
        } else {
            turnIndicator.textContent = `等待 ${currentPlayerNick} 落子...`;
        }
    }
    // 渲染棋盘
    renderBoard(board, players);

    // AI 思考期间短暂加密刷新，落子后更快呈现
    if (state.status === 'playing' && state.ai_thinking) {
        setTimeout(() => {
            if (currentRoomId && gameState && gameState.ai_thinking) {
                updateGameState();
            }
        }, 450);
    }
}

/**
 * 渲染棋盘
 * 
 * 核心原则：
 * 1. 棋子状态（occupied）和染色状态（color）是完全独立的
 * 2. 棋子通过 CSS ::before 伪元素显示（永远不变）
 * 3. 染色状态只影响背景色
 * 4. CSS 类名严格区分：occupied-p1/p2（棋子）和 colored-p1/p2（背景）
 */
function renderBoard(board, players) {
    const boardElement = document.getElementById('board');
    
    // 首次渲染：创建100个格子
    if (boardElement.children.length === 0) {
        for (let r = 0; r < 10; r++) {
            for (let c = 0; c < 10; c++) {
                const cell = document.createElement('div');
                cell.className = 'cell';
                cell.dataset.row = r;
                cell.dataset.col = c;
                cell.addEventListener('click', onCellClick);
                boardElement.appendChild(cell);
            }
        }
    }
    // 更新格子状态
    const cells = boardElement.children;
    for (let r = 0; r < 10; r++) {
        for (let c = 0; c < 10; c++) {
            const index = r * 10 + c;
            const cell = cells[index];
            const cellData = board[r][c];
            
            // 重置类名,只保留基础 cell 类
            cell.className = 'cell';
            
            // 清除之前的数据属性
            cell.removeAttribute('data-move-number');
            
            // 1. 先处理染色状态(背景色)
            if (cellData.color) {
                const colorPlayerIdx = players.indexOf(cellData.color);
                if (colorPlayerIdx !== -1) {
                    // 使用 colored-p1 或 colored-p2 表示染色
                    cell.classList.add('colored-p' + (colorPlayerIdx + 1));
                }
            }
            
            // 2. 再处理占据状态(棋子)
            // 棋子会通过 ::before 伪元素显示在背景色之上
            if (cellData.occupied) {
                const occupiedPlayerIdx = players.indexOf(cellData.occupied);
                if (occupiedPlayerIdx !== -1) {
                    // 使用 occupied 表示有棋子
                    // 使用 piece-p1 或 piece-p2 表示棋子颜色
                    cell.classList.add('occupied', 'piece-p' + (occupiedPlayerIdx + 1));
                    
                    // 3. 添加落子序号
                    if (cellData.move_number) {
                        cell.setAttribute('data-move-number', cellData.move_number);
                    }
                }
            }
        }
    }
}

/**
 * 点击棋盘格子
 */
function onCellClick(e) {
    // 观众模式禁止点击
    if (myRole === 'spectator') {
        showMessage('旁观模式不能落子', 'error');
        return;
    }
    
    if (!gameState || gameState.status !== 'playing') {
        return;
    }
    
    // 检查是否轮到我
    if (gameState.current_turn !== myUserId) {
        showMessage('还没轮到你', 'error');
        return;
    }
    
    const row = parseInt(e.target.dataset.row);
    const col = parseInt(e.target.dataset.col);
    
    // 发送落子请求
    fetch(`/api/game/${currentRoomId}/move`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ row, col })
    })
    .then(res => res.json())
    .then(data => {
        if (data.success) {
            // 立即更新一次状态
            updateGameState();
        } else {
            showMessage(data.msg, 'error');
        }
    })
    .catch(err => {
        console.error('落子失败:', err);
        showMessage('落子失败', 'error');
    });
}

/**
 * 认输
 */
function resign() {
    // 观众不能认输
    if (myRole === 'spectator') {
        showMessage('旁观模式不能认输', 'error');
        return;
    }
    
    if (!confirm('确定要认输吗？')) {
        return;
    }
    
    fetch(`/api/game/${currentRoomId}/resign`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' }
    })
    .then(res => res.json())
    .then(data => {
        if (data.success) {
            showMessage('已认输', 'success');
            // 触发一次更新以显示结果
            updateGameState();
        } else {
            showMessage(data.msg, 'error');
        }
    })
    .catch(err => {
        console.error('认输失败:', err);
        showMessage('认输失败', 'error');
    });
}

/**
 * 显示游戏结果
 */
function showGameResult(state) {
    const { winner, players, nicknames, scores, resigned_player } = state;
    
    let resultText = '';
    
    if (resigned_player) {
        const resignedNick = nicknames[resigned_player];
        resultText = `${resignedNick} 认输`;
    } else if (winner) {
        const winnerNick = nicknames[winner];
        resultText = `${winnerNick} 获胜！`;
    } else {
        resultText = '平局！';
    }
    
    // 显示结果
    document.getElementById('winner-text').textContent = resultText;
    
    const finalScoresDiv = document.getElementById('final-scores');
    finalScoresDiv.innerHTML = `
        <div>${nicknames[players[0]]}: ${scores[players[0]]} 格</div>
        <div>${nicknames[players[1]]}: ${scores[players[1]]} 格</div>
    `;
    
    showModal('result-modal');
}

/**
 * 再来一局
 */
function playAgain() {
    hideModal('result-modal');
    currentRoomId = null;
    myPlayerIndex = null;
    gameState = null;
    showPage('lobby-page');
}

/**
 * 回到首页
 */
function backToLobby() {
    hideModal('result-modal');
    hideModal('join-room-modal');
    hideModal('spectate-room-modal');
    hideModal('ai-game-modal');
    stopPolling();
    currentRoomId = null;
    myPlayerIndex = null;
    myRole = null;
    gameState = null;
    showPage('lobby-page');
}