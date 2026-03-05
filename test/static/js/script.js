let currentChatId = null;
let ws = null;
let eventSource = null;
let unreadMessages = new Set();
let isScrolling = false;
let scrollTimeout;
let pollingInterval = null;
let reconnectAttempts = 0;
const MAX_RECONNECT_ATTEMPTS = 5;
let healthCheckInterval = null;
let lastHeartbeat = Date.now();
let connectionLostTimer = null;
let isPollingActive = false; // Флаг для отслеживания активности polling
let isReconnecting = false;   // Флаг для предотвращения множественных попыток переподключения
let currentReplyTarget = {
    messageId: null,
    userName: null,
    text: null
};

// Функция обновления статуса подключения
function updateConnectionStatus(status, message) {
    const statusDiv = document.getElementById('connectionStatus');
    const indicator = document.getElementById('statusIndicator');
    const statusText = document.getElementById('statusText');

    if (!statusDiv || !indicator || !statusText) return;

    // Удаляем старые классы
    indicator.classList.remove('connected', 'disconnected', 'connecting');

    switch(status) {
        case 'connected':
            indicator.classList.add('connected');
            statusText.textContent = message || 'Подключено к серверу';
            statusDiv.style.backgroundColor = '#e8f5e8';
            reconnectAttempts = 0;
            isReconnecting = false;
            // Отменяем таймер потери соединения
            if (connectionLostTimer) {
                clearTimeout(connectionLostTimer);
                connectionLostTimer = null;
            }
            break;
        case 'disconnected':
            indicator.classList.add('disconnected');
            statusText.textContent = message || 'Отключено от сервера';
            statusDiv.style.backgroundColor = '#ffebee';
            break;
        case 'connecting':
            indicator.classList.add('connecting');
            statusText.textContent = message || 'Подключение...';
            statusDiv.style.backgroundColor = '#fff8e1';
            break;
        case 'error':
            indicator.classList.add('disconnected');
            statusText.textContent = message || 'Ошибка подключения';
            statusDiv.style.backgroundColor = '#ffebee';
            break;
    }
}

// Функция для проверки доступности сервера
async function checkServerHealth() {
    // Если уже идет процесс переподключения, не запускаем новый
    if (isReconnecting) {
        console.log('Переподключение уже выполняется, пропускаем...');
        return false;
    }

    const controller = new AbortController();
    const timeoutId = setTimeout(() => controller.abort(), 5000); // Таймаут 5 секунд

    try {
        const response = await fetch('/chats', {
            method: 'GET',
            headers: {
                'Cache-Control': 'no-cache',
                'Pragma': 'no-cache'
            },
            signal: controller.signal
        });

        clearTimeout(timeoutId);

        if (response.ok) {
            // Сервер доступен
            if (eventSource && eventSource.readyState === EventSource.CLOSED) {
                // Если SSE отключен, но сервер доступен, пробуем переподключить
                connectChatsSSE();
            }
            updateConnectionStatus('connected', 'Сервер доступен');

            // Останавливаем polling если он был запущен
            stopHttpPolling();

            return true;
        } else {
            throw new Error(`Сервер вернул ошибку: ${response.status}`);
        }
    } catch (error) {
        clearTimeout(timeoutId);

        if (error.name === 'AbortError') {
            console.error('Таймаут проверки сервера');
            updateConnectionStatus('error', 'Сервер не отвечает (таймаут)');
        } else {
            console.error('Ошибка проверки сервера:', error);
            updateConnectionStatus('error', 'Сервер недоступен');
        }

        // Если сервер недоступен, пробуем переподключить SSE
        if (eventSource) {
            eventSource.close();
            eventSource = null;
        }

        // Запускаем HTTP polling как запасной вариант (только если он еще не запущен)
        if (!isPollingActive) {
            startHttpPolling();
        }

        return false;
    }
}

// Функция остановки HTTP polling
function stopHttpPolling() {
    if (pollingInterval) {
        console.log('Остановка HTTP polling');
        clearInterval(pollingInterval);
        pollingInterval = null;
        isPollingActive = false;
    }
}

// Периодическая проверка здоровья сервера
function startHealthCheck() {
    if (healthCheckInterval) {
        clearInterval(healthCheckInterval);
    }

    // Проверяем каждые 10 секунд
    healthCheckInterval = setInterval(async () => {
        // Если есть активное SSE соединение, используем пинг
        if (eventSource && eventSource.readyState === EventSource.OPEN) {
            await pingServer();

            // Если давно не было heartbeat, проверяем соединение
            if (Date.now() - lastHeartbeat > 15000) {
                console.log('Нет heartbeat, проверяем соединение...');
                checkServerHealth();
            }
        } else {
            // Если SSE нет, проверяем сервер напрямую
            await checkServerHealth();
        }
    }, 10000);

    // Также проверяем при восстановлении соединения
    window.addEventListener('online', () => {
        console.log('Соединение восстановлено');
        checkServerHealth();
    });
}

async function pingServer() {
    try {
        const controller = new AbortController();
        const timeoutId = setTimeout(() => controller.abort(), 3000);

        const response = await fetch('/ping', {
            method: 'GET',
            headers: {
                'Cache-Control': 'no-cache'
            },
            signal: controller.signal
        });

        clearTimeout(timeoutId);

        if (response.ok) {
            lastHeartbeat = Date.now();
            if (eventSource && eventSource.readyState === EventSource.OPEN) {
                updateConnectionStatus('connected', 'Сервер доступен');
            }
            return true;
        } else {
            throw new Error('Ping failed');
        }
    } catch (error) {
        console.error('Ping error:', error);
        // Если пинг не прошел, проверяем здоровье сервера
        checkServerHealth();
        return false;
    }
}

// Подключение к SSE для списка чатов
function connectChatsSSE() {
    // Предотвращаем множественные попытки подключения
    if (isReconnecting) {
        console.log('Уже выполняется переподключение, пропускаем...');
        return;
    }

    const sseUrl = `${window.location.protocol}//${window.location.host}/sse/chats`;
    console.log("Подключение к SSE чатов:", sseUrl);

    updateConnectionStatus('connecting', 'Подключение к серверу...');
    isReconnecting = true;

    try {
        if (eventSource) {
            eventSource.close();
            eventSource = null;
        }

        eventSource = new EventSource(sseUrl);

        eventSource.onopen = () => {
            console.log("SSE для чатов подключён");
            updateConnectionStatus('connected', 'Подключено к серверу');
            reconnectAttempts = 0;
            lastHeartbeat = Date.now();
            isReconnecting = false;

            // Останавливаем polling если он был запущен
            stopHttpPolling();
        };

        eventSource.onmessage = (event) => {
            // Обновляем heartbeat при получении любого сообщения
            lastHeartbeat = Date.now();

            try {
                const data = JSON.parse(event.data);
                console.log("Получено сообщение от SSE:", data);

                if (data.type === "update_unread") {
                    updateChatUnreadCount(data.chat_id, data.unread_count);
                }
            } catch (e) {
                console.error("Ошибка парсинга сообщения:", e);
            }
        };

        eventSource.onerror = (error) => {
            console.error("Ошибка SSE для чатов:", error);

            // Проверяем состояние соединения
            if (eventSource.readyState === EventSource.CLOSED) {
                console.log("SSE соединение закрыто");
                updateConnectionStatus('disconnected', 'Соединение потеряно');

                reconnectAttempts++;

                if (reconnectAttempts > MAX_RECONNECT_ATTEMPTS) {
                    updateConnectionStatus('error', 'Не удалось подключиться к серверу');
                    isReconnecting = false;
                    // Переключаемся на HTTP polling
                    if (!isPollingActive) {
                        startHttpPolling();
                    }
                } else {
                    updateConnectionStatus('connecting', `Переподключение... (попытка ${reconnectAttempts}/${MAX_RECONNECT_ATTEMPTS})`);

                    // Проверяем, доступен ли сервер
                    checkServerHealth().then(isAvailable => {
                        if (isAvailable) {
                            // Если сервер доступен, пробуем переподключить SSE
                            const delay = Math.min(1000 * Math.pow(2, reconnectAttempts), 30000);
                            setTimeout(() => {
                                isReconnecting = false; // Сбрасываем флаг перед новой попыткой
                                connectChatsSSE();
                            }, delay);
                        } else {
                            isReconnecting = false;
                        }
                    });
                }
            } else if (eventSource.readyState === EventSource.CONNECTING) {
                updateConnectionStatus('connecting', 'Переподключение...');
            }
        };

    } catch (error) {
        console.error("Не удалось создать SSE:", error);
        updateConnectionStatus('error', 'Ошибка создания подключения');
        isReconnecting = false;
        if (!isPollingActive) {
            startHttpPolling();
        }
    }
}

// Запуск HTTP polling как запасной вариант
function startHttpPolling() {
    if (isPollingActive) {
        console.log('HTTP polling уже активен');
        return;
    }

    console.log("Запуск HTTP polling");
    isPollingActive = true;
    updateConnectionStatus('connecting', 'Используется резервное подключение...');

    // Сразу проверяем сервер
    checkServerHealth().then(isAvailable => {
        if (isAvailable) {
            // Если сервер доступен, запускаем polling для загрузки чатов
            pollingInterval = setInterval(async () => {
                if (!isPollingActive) {
                    clearInterval(pollingInterval);
                    return;
                }

                const isServerAvailable = await checkServerHealth();
                if (isServerAvailable) {
                    loadChats();
                    updateConnectionStatus('connected', 'Резервное подключение');
                }
            }, 5000);
        } else {
            // Если сервер недоступен, просто проверяем его доступность через интервал
            pollingInterval = setInterval(async () => {
                if (!isPollingActive) {
                    clearInterval(pollingInterval);
                    return;
                }
                await checkServerHealth();
            }, 5000);
        }
    });
}

// Подключение к WebSocket конкретного чата
function connectWebSocket(chatId) {
    if (!chatId) return;

    const protocol = window.location.protocol === "https:" ? "wss://" : "ws://";
    const host = window.location.host;
    const wsUrl = `${protocol}${host}/ws/${chatId}`;
    console.log("Подключение к WebSocket чата:", wsUrl);

    try {
        if (ws) {
            ws.close();
        }

        ws = new WebSocket(wsUrl);

        ws.onopen = () => {
            console.log(`WebSocket подключён к чату ${chatId}`);
        };

        ws.onmessage = (event) => {
            try {
                const data = JSON.parse(event.data);
                console.log("Получено сообщение от чата:", data);

                if (data.type === "new_message") {
                    if (data.chat_id && data.chat_id != currentChatId) {
                        console.log(`Сообщение для чата ${data.chat_id}, игнорируем в чате ${currentChatId}`);
                        return;
                    }

                    appendMessage(data, data.is_read === false);
                    if (data.from_user !== 'operator' && data.is_read === false) {
                        unreadMessages.add(data.timestamp_ms);
                        updateCurrentChatUnreadCount(unreadMessages.size);
                    }
                } else if (data.type === "messages_read") {
                    if (data.unread_count !== undefined) {
                        unreadMessages.clear();
                        updateCurrentChatUnreadCount(data.unread_count);
                    }
                }
            } catch (e) {
                console.error("Ошибка парсинга сообщения чата:", e);
            }
        };

        ws.onerror = (error) => {
            console.error(`Ошибка WebSocket чата ${chatId}:`, error);
            showTemporaryNotification('Ошибка соединения с чатом', 'error');
        };

        ws.onclose = (event) => {
            console.log(`WebSocket чата ${chatId} закрыт, код:`, event.code);
            // Пытаемся переподключиться только если чат все еще активен
            if (currentChatId === chatId) {
                setTimeout(() => connectWebSocket(chatId), 3000);
            }
        };
    } catch (error) {
        console.error("Не удалось создать WebSocket чата:", error);
    }
}

// Функция для показа временных уведомлений
function showTemporaryNotification(message, type = 'info') {
    let notification = document.getElementById('temporary-notification');
    if (!notification) {
        notification = document.createElement('div');
        notification.id = 'temporary-notification';
        notification.style.cssText = `
            position: fixed;
            bottom: 20px;
            right: 20px;
            padding: 12px 20px;
            border-radius: 8px;
            background: white;
            box-shadow: 0 4px 12px rgba(0,0,0,0.15);
            z-index: 1001;
            animation: slideIn 0.3s ease;
            max-width: 300px;
        `;
        document.body.appendChild(notification);
    }

    const colors = {
        error: '#f44336',
        warning: '#ff9800',
        success: '#4CAF50',
        info: '#2196F3'
    };

    notification.style.borderLeft = `4px solid ${colors[type] || colors.info}`;
    notification.textContent = message;

    setTimeout(() => {
        if (notification && notification.parentNode) {
            notification.style.animation = 'slideOut 0.3s ease';
            setTimeout(() => {
                if (notification && notification.parentNode) {
                    notification.parentNode.removeChild(notification);
                }
            }, 300);
        }
    }, 3000);
}

// Добавляем CSS для анимаций уведомлений
const style = document.createElement('style');
style.textContent = `
    @keyframes slideIn {
        from {
            transform: translateX(100%);
            opacity: 0;
        }
        to {
            transform: translateX(0);
            opacity: 1;
        }
    }
    
    @keyframes slideOut {
        from {
            transform: translateX(0);
            opacity: 1;
        }
        to {
            transform: translateX(100%);
            opacity: 0;
        }
    }
`;
document.head.appendChild(style);

// Функция для проверки, находится ли скролл внизу
function isScrolledToBottom(element) {
    return element.scrollHeight - element.scrollTop - element.clientHeight < 50;
}


function setReplyTarget(messageId, userName, text) {
    currentReplyTarget = { messageId, userName, text };
    showReplyIndicator();
}

function showReplyIndicator() {
    const replyIndicator = document.getElementById('reply-indicator');
    if (replyIndicator) {
        replyIndicator.style.display = 'flex';
        replyIndicator.innerHTML = `
            <span>Ответ на сообщение от ${currentReplyTarget.userName}: ${currentReplyTarget.text.substring(0, 30)}...</span>
            <button type="button" onclick="cancelReply()">✕</button>
        `;
    }
}

function cancelReply() {
    currentReplyTarget = { messageId: null, userName: null, text: null };
    const replyIndicator = document.getElementById('reply-indicator');
    if (replyIndicator) {
        replyIndicator.style.display = 'none';
    }
}

// Добавить сообщение в DOM
function appendMessage(msg, isUnread = false) {
    const container = document.getElementById("chat-user");
    if (!container) return;

    const wasAtBottom = isScrolledToBottom(container);

    const div = document.createElement("div");
    div.className = "message";
    div.setAttribute("data-message-id", msg.message_id);

    // Определяем отправителя
    if (msg.from_user === 'operator') {
        div.classList.add('message-operator');
    } else {
        div.classList.add('message-client');
    }

    if (isUnread) {
        div.classList.add("unread");
        div.setAttribute("data-timestamp", msg.timestamp_ms);
    }

    // Если это ответ, показываем цитату
    if (msg.reply_to_message_id) {
        const replyBlock = document.createElement("div");
        replyBlock.className = "reply-block";
        replyBlock.setAttribute("data-reply-to", msg.reply_to_message_id);
        replyBlock.innerHTML = `<span>↩ Ответ на сообщение</span>`;

        // Добавляем обработчик клика для перехода к исходному сообщению
        replyBlock.addEventListener('click', (e) => {
            e.stopPropagation();
            scrollToMessage(msg.reply_to_message_id);
        });

        div.appendChild(replyBlock);
    }

    // Отправитель
    const fromDiv = document.createElement("div");
    fromDiv.className = "from";
    fromDiv.textContent = msg.name || msg.from_user;

    // Текст сообщения
    const textDiv = document.createElement("div");
    textDiv.className = "text";
    let text = msg.text
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/\n/g, '<br>');
    textDiv.innerHTML = text;

    // Время
    const timeDiv = document.createElement("div");
    timeDiv.className = "timestamp";
    timeDiv.textContent = new Date(msg.timestamp_ms).toLocaleTimeString();

    // Кнопка ответа (появляется при наведении)
    const replyButton = document.createElement("button");
    replyButton.className = "reply-button";
    replyButton.textContent = "Ответить";
    replyButton.onclick = (e) => {
        e.stopPropagation();
        setReplyTarget(msg.message_id, msg.name || msg.from_user, msg.text);
    };

    // Собираем сообщение
    div.appendChild(fromDiv);
    div.appendChild(textDiv);
    div.appendChild(timeDiv);
    div.appendChild(replyButton);
    container.appendChild(div);

    // Автоскролл
    if (wasAtBottom || msg.from_user === 'operator') {
        container.scrollTop = container.scrollHeight;
    }
}

// Функция для прокрутки к сообщению по его message_id
function scrollToMessage(messageId) {
    const container = document.getElementById("chat-user");
    const targetMessage = container.querySelector(`.message[data-message-id="${messageId}"]`);
    if (targetMessage) {
        targetMessage.scrollIntoView({ behavior: 'smooth', block: 'center' });
        // Временная подсветка
        targetMessage.style.transition = 'background-color 0.5s';
        targetMessage.style.backgroundColor = '#ffffcc';
        setTimeout(() => {
            targetMessage.style.backgroundColor = '';
        }, 1000);
    } else {
        console.log('Сообщение не найдено в DOM');
    }
}

// Обновить счетчик для конкретного чата в списке
function updateChatUnreadCount(chatId, count) {
    const chatItems = document.querySelectorAll('#chats li');
    chatItems.forEach(li => {
        if (li.getAttribute('data-chat-id') == chatId) {
            const oldBadge = li.querySelector('.unread-badge');
            if (oldBadge) oldBadge.remove();

            if (count > 0) {
                const badge = document.createElement('span');
                badge.className = 'unread-badge';
                badge.textContent = count;
                li.appendChild(badge);
            }

            if (currentChatId == chatId) {
                updateCurrentChatUnreadCount(count);
            }
        }
    });
}

// Обновить счетчик в текущем чате
function updateCurrentChatUnreadCount(count) {
    const chatUserDiv = document.getElementById('chat-user');
    if (chatUserDiv && currentChatId) {
        let userName = `Чат ${currentChatId}`;
        const chatItem = document.querySelector(`#chats li[data-chat-id="${currentChatId}"]`);
        if (chatItem) {
            const fullText = chatItem.textContent;
            userName = fullText.replace(/\d+$/, '').trim();
        }

        // Удаляем старый заголовок если есть
        const oldHeader = chatUserDiv.querySelector('.chat-header');
        if (oldHeader) {
            oldHeader.remove();
        }

        // Создаем новый заголовок
        const headerDiv = document.createElement('div');
        headerDiv.className = 'chat-header';
        headerDiv.innerHTML = `${userName} ${count > 0 ? `<span class="unread-badge-small">${count}</span>` : ''}`;

        // Вставляем заголовок в начало контейнера
        chatUserDiv.insertBefore(headerDiv, chatUserDiv.firstChild);
    }
}

// Проверка видимости непрочитанных сообщений
function checkVisibleUnreadMessages() {
    if (!currentChatId) return;

    const container = document.getElementById("chat-user");
    const unreadElements = container.querySelectorAll('.message.unread');
    if (unreadElements.length === 0) return;

    const containerRect = container.getBoundingClientRect();
    const messagesToMark = [];

    unreadElements.forEach(el => {
        const rect = el.getBoundingClientRect();
        if (rect.top >= containerRect.top && rect.bottom <= containerRect.bottom) {
            messagesToMark.push(el.getAttribute('data-timestamp'));
            el.classList.remove('unread');
        }
    });

    if (messagesToMark.length > 0) {
        markMessagesAsReadOnServer(currentChatId, messagesToMark);
    }
}

// Отметить сообщения как прочитанные на сервере
async function markMessagesAsReadOnServer(chatId, timestamps) {
    try {
        const response = await fetch(`/mark_read/${chatId}`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({ timestamps: timestamps })
        });

        const data = await response.json();
        if (response.ok) {
            timestamps.forEach(ts => unreadMessages.delete(parseInt(ts)));
            if (data.unread_count !== undefined) {
                updateCurrentChatUnreadCount(data.unread_count);
            }
        }
    } catch (err) {
        console.error('Ошибка при отметке прочитанных:', err);
        showTemporaryNotification('Ошибка при отметке сообщений', 'error');
    }
}

// Открыть чат
async function openChat(chatId) {
    console.log("Открываем чат:", chatId);

    if (ws) {
        ws.close();
        ws = null;
    }

    currentChatId = chatId;
    document.getElementById("current-chat-id").value = chatId;
    document.getElementById("reply-form").style.display = "flex";

    try {
        const res = await fetch(`/messages/${chatId}`);

        if (!res.ok) {
            throw new Error(`HTTP error! status: ${res.status}`);
        }

        const data = await res.json();

        const container = document.getElementById("chat-user");
        container.innerHTML = "";

        unreadMessages.clear();

        if (data.messages && data.messages.length > 0) {
            data.messages.forEach(msg => {
                const isUnread = msg.from_user !== 'operator' && !msg.is_read;
                appendMessage(msg, isUnread);
                if (isUnread) {
                    unreadMessages.add(msg.timestamp_ms);
                }
            });

            setTimeout(() => {
                container.scrollTop = container.scrollHeight;
            }, 100);
        } else {
            container.textContent = "Нет сообщений.";
        }

        connectWebSocket(chatId);

        container.addEventListener('scroll', () => {
            if (!isScrolling) {
                isScrolling = true;
            }
            clearTimeout(scrollTimeout);
            scrollTimeout = setTimeout(() => {
                checkVisibleUnreadMessages();
                isScrolling = false;
            }, 100);
        });

        setTimeout(checkVisibleUnreadMessages, 500);
        loadChats();

    } catch (error) {
        console.error("Ошибка загрузки сообщений:", error);
        showTemporaryNotification('Ошибка загрузки сообщений', 'error');
        updateConnectionStatus('error', 'Ошибка загрузки данных');
    }
}

document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible') {
        console.log('Страница стала видимой, проверяем соединение');
        checkServerHealth();
    }
});

// Отправка формы
document.addEventListener("DOMContentLoaded", function() {
    console.log("DOM загружен");
    // Проверяем здоровье сервера при загрузке
    checkServerHealth();

    var replyForm = document.getElementById("reply-form");
    if (replyForm) {
        replyForm.onsubmit = async (event) => {
            event.preventDefault();
            const formData = new FormData(event.target);
            const text = formData.get('text');
            const chatId = document.getElementById("current-chat-id").value;

            if (!chatId) return;

            try {
                let response;
                if (currentReplyTarget.messageId) {
                    // Отправляем как ответ
                    response = await fetch('/api/replyMessage', {
                        method: 'POST',
                        headers: {
                            'Content-Type': 'application/json',
                            'X-Operator-Secret': 'your-secret-here'  // замените на реальный секрет
                        },
                        body: JSON.stringify({
                            reply_to_message_id: currentReplyTarget.messageId,
                            text: text,
                            chat_id: chatId
                        })
                    });
                } else {
                    // Обычное сообщение
                    response = await fetch('/send', {
                        method: 'POST',
                        body: formData
                    });
                }

                if (response.ok) {
                    document.getElementById("reply-text").value = '';
                    cancelReply();  // сбрасываем состояние ответа
                    showTemporaryNotification('Сообщение отправлено', 'success');
                } else {
                    const error = await response.json();
                    throw new Error(error.message || 'Ошибка отправки');
                }
            } catch (err) {
                console.error("Ошибка отправки:", err);
                showTemporaryNotification(err.message, 'error');
            }
        };
    }
    loadChats();
    connectChatsSSE();
    startHealthCheck();
});

// Загрузка списка чатов

async function loadChats() {
    try {
        const res = await fetch("/chats");
        const data = await res.json();

        const list = document.getElementById("chats");
        list.innerHTML = "";

        if (data.chats && data.chats.length > 0) {
            data.chats.forEach(chat => {
                const li = document.createElement("li");

                // Для групповых чатов показываем название группы и иконку
                let chatDisplayName = chat.chat_name;
                if (chat.chat_type === 'group') {
                    chatDisplayName = '👥 ' + chatDisplayName;
                } else if (chat.chat_type === 'channel') {
                    chatDisplayName = '📢 ' + chatDisplayName;
                }

                li.textContent = chatDisplayName;
                li.setAttribute('data-chat-id', chat.chat_id);
                li.onclick = () => openChat(chat.chat_id);

                if (chat.chat_id == currentChatId) {
                    li.classList.add("active");
                }

                if (chat.unread_count > 0) {
                    const badge = document.createElement('span');
                    badge.className = 'unread-badge';
                    badge.textContent = chat.unread_count;
                    li.appendChild(badge);
                }

                list.appendChild(li);
            });
        } else {
            list.innerHTML = "<li>Нет чатов</li>";
        }
    } catch (error) {
        console.error("Ошибка загрузки чатов:", error);
        showTemporaryNotification('Ошибка загрузки списка чатов', 'error');
    }
}

// Очистка при выгрузке страницы
window.addEventListener('beforeunload', function() {
    if (ws) {
        ws.close();
    }
    if (eventSource) {
        eventSource.close();
    }
    stopHttpPolling();
    if (healthCheckInterval) {
        clearInterval(healthCheckInterval);
    }
    if (connectionLostTimer) {
        clearTimeout(connectionLostTimer);
    }
});