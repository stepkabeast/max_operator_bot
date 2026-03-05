let currentChatId = null;
let ws = null;
let eventSource = null;
let unreadMessages = new Set();
let isScrolling = false;
let scrollTimeout;
let pollingInterval = null;
let userScrolled = false; // Флаг, указывающий, что пользователь прокрутил вручную

// Подключение к SSE для списка чатов
function connectChatsSSE() {
    const sseUrl = `${window.location.protocol}//${window.location.host}/sse/chats`;
    console.log("Подключение к SSE чатов:", sseUrl);

    try {
        if (eventSource) {
            eventSource.close();
        }

        eventSource = new EventSource(sseUrl);

        eventSource.onopen = () => {
            console.log("SSE для чатов подключён");
            // Останавливаем polling если он был запущен
            if (pollingInterval) {
                clearInterval(pollingInterval);
                pollingInterval = null;
            }
        };

        eventSource.onmessage = (event) => {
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
            eventSource.close();
            // Переключаемся на HTTP polling
            startHttpPolling();
            // Пробуем переподключиться через 5 секунд
            setTimeout(connectChatsSSE, 5000);
        };

    } catch (error) {
        console.error("Не удалось создать SSE:", error);
        startHttpPolling();
    }
}

// Запуск HTTP polling как запасной вариант
function startHttpPolling() {
    if (!pollingInterval) {
        console.log("Запуск HTTP polling");
        pollingInterval = setInterval(() => {
            loadChats();
        }, 5000);
    }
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

                // Проверяем, что сообщение предназначено для текущего открытого чата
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
        };

        ws.onclose = (event) => {
            console.log(`WebSocket чата ${chatId} закрыт, код:`, event.code);
            setTimeout(() => connectWebSocket(chatId), 3000);
        };
    } catch (error) {
        console.error("Не удалось создать WebSocket чата:", error);
    }
}

// Обновить счетчик для конкретного чата в списке
function updateChatUnreadCount(chatId, count) {
    const chatItems = document.querySelectorAll('#chats li');
    chatItems.forEach(li => {
        if (li.getAttribute('data-chat-id') == chatId) {
            // Удаляем старый счетчик если есть
            const oldBadge = li.querySelector('.unread-badge');
            if (oldBadge) oldBadge.remove();

            if (count > 0) {
                const badge = document.createElement('span');
                badge.className = 'unread-badge';
                badge.textContent = count;
                li.appendChild(badge);
            }

            // Если это текущий открытый чат, обновляем и заголовок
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
        // Находим имя пользователя
        let userName = `Чат ${currentChatId}`;
        const chatItem = document.querySelector(`#chats li[data-chat-id="${currentChatId}"]`);
        if (chatItem) {
            // Извлекаем имя без учета цифр в конце
            const fullText = chatItem.textContent;
            // Убираем цифры в конце (счетчик)
            userName = fullText.replace(/\d+$/, '').trim();
        }

        // Обновляем заголовок
        //const headerDiv = document.createElement('div');
        //headerDiv.className = 'chat-header';
        // headerDiv.innerHTML = `${userName} ${count > 0 ? `<span class="unread-badge-small">${count}</span>` : ''}`;

        // Вставляем заголовок в начало контейнера если его нет
        if (!chatUserDiv.querySelector('.chat-header')) {
            chatUserDiv.insertBefore(headerDiv, chatUserDiv.firstChild);
        } else {
            const oldHeader = chatUserDiv.querySelector('.chat-header');
            oldHeader.innerHTML = `${userName} ${count > 0 ? `<span class="unread-badge-small">${count}</span>` : ''}`;
        }
    }
}

// Функция для проверки, находится ли скролл внизу
function isScrolledToBottom(element) {
    // Добавляем небольшой допуск в 50px для учета погрешности
    return element.scrollHeight - element.scrollTop - element.clientHeight < 50;
}

// Добавить сообщение в DOM - ИСПРАВЛЕННАЯ ВЕРСИЯ
function appendMessage(msg, isUnread = false) {
    const container = document.getElementById("chat-user");

    // Проверяем, что контейнер существует и это правильный чат
    if (!container) return;

    // Проверяем, был ли пользователь внизу перед добавлением сообщения
    const wasAtBottom = isScrolledToBottom(container);

    const div = document.createElement("div");
    div.className = "message";
    if (isUnread) {
        div.classList.add("unread");
        div.setAttribute("data-timestamp", msg.timestamp_ms);
    }

    const fromDiv = document.createElement("div");
    fromDiv.className = "from";
    fromDiv.textContent = msg.name || msg.from_user;

    const small = document.createElement("small");
    small.textContent = " " + new Date(msg.timestamp_ms).toLocaleTimeString();
    fromDiv.appendChild(small);

    const textDiv = document.createElement("div");
    textDiv.className = "text";

    let text = msg.text
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/\n/g, '<br>');

    textDiv.innerHTML = text;
    div.appendChild(fromDiv);
    div.appendChild(textDiv);
    container.appendChild(div);

    // Автоматически скроллим вниз ТОЛЬКО если пользователь был внизу
    // ИЛИ если сообщение от самого оператора (он отправил и хочет видеть результат)
    if (wasAtBottom || msg.from_user === 'operator') {
        container.scrollTop = container.scrollHeight;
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
        // Проверяем, видно ли сообщение в контейнере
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
    }
}

// Открыть чат
async function openChat(chatId) {
    console.log("Открываем чат:", chatId);

    // Закрываем предыдущее WebSocket соединение
    if (ws) {
        ws.close();
        ws = null;
    }

    currentChatId = chatId;
    document.getElementById("current-chat-id").value = chatId;
    document.getElementById("reply-form").style.display = "flex";

    try {
        const res = await fetch(`/messages/${chatId}`);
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

            // При открытии чата всегда скроллим вниз, чтобы видеть последние сообщения
            setTimeout(() => {
                container.scrollTop = container.scrollHeight;
            }, 100);
        } else {
            container.textContent = "Нет сообщений.";
        }

        // Подключаем WebSocket для этого чата
        connectWebSocket(chatId);

        // Добавляем обработчик скролла для отслеживания ручной прокрутки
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

        // Проверяем видимые сообщения сразу после загрузки
        setTimeout(checkVisibleUnreadMessages, 500);

        // Обновляем список чатов чтобы подсветить активный
        loadChats();

    } catch (error) {
        console.error("Ошибка загрузки сообщений:", error);
    }
}

// Отправка формы
document.addEventListener("DOMContentLoaded", function(){
    console.log("DOM загружен");

    var replyForm = document.getElementById("reply-form");
    if (replyForm) {
        replyForm.onsubmit = async (event) => {
            event.preventDefault();
            const formData = new FormData(event.target);

            try {
                const response = await fetch('/send', {
                    method: 'POST',
                    body: formData
                });

                if (response.ok) {
                    document.getElementById("reply-text").value = '';
                } else {
                    alert("Ошибка отправки");
                }
            } catch (err) {
                console.error("Ошибка отправки:", err);
            }
        };
    }

    // Загружаем список чатов
    loadChats();

    // Подключаем SSE для списка чатов
    connectChatsSSE();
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
                li.textContent = chat.user_name || `Чат ${chat.chat_id}`;
                li.setAttribute('data-chat-id', chat.chat_id);
                li.onclick = () => openChat(chat.chat_id);

                if (chat.chat_id == currentChatId) {
                    li.classList.add("active");
                }

                // Добавляем счетчик непрочитанных если есть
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
    if (pollingInterval) {
        clearInterval(pollingInterval);
    }
});