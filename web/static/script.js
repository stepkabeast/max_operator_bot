// web/static/script.js

const OPERATOR_SECRET = prompt("Введите секретный ключ оператора:");
const messagesDiv = document.getElementById('messages-list');
const chatsList = document.getElementById('chatsList');
const currentChatIdSpan = document.getElementById('currentChatId');
const currentChatNameSpan = document.getElementById('currentChatName');
let selectedChatId = null;
let selectedChatName = null;

async function loadMessages() {
    try {
        console.log('Запрос к /api/messages...');
        let url = '/api/messages?limit=50';
        if (selectedChatId) {
            url += `&chat_id=${selectedChatId}`;
        }
        const res = await fetch(url);
        console.log('Статус ответа:', res.status);

        if (!res.ok) {
            throw new Error(`HTTP error! status: ${res.status}`);
        }

        const messages = await res.json();
        console.log('Получены сообщения:', messages);

        if (messages.length === 0) {
            messagesDiv.innerHTML = '<div class="empty-message">Нет сообщений</div>';
            return;
        }

        renderMessages(messages);
    } catch (e) {
        console.error('Ошибка:', e);
        // Показываем ошибку прямо на странице
        messagesDiv.innerHTML = `<div class="error-message">Ошибка загрузки: ${e.message}</div>`;
    }
}

function renderMessages(messages) {
    if (!messagesDiv) return;

    // Группируем сообщения по chat_id только если не выбран конкретный чат
    if (!selectedChatId && messages.length > 0) {
        const messagesByChat = {};
        messages.forEach(msg => {
            if (!messagesByChat[msg.chat_id]) {
                messagesByChat[msg.chat_id] = [];
            }
            messagesByChat[msg.chat_id].push(msg);
        });

        // Сортируем чаты по последнему сообщению (сначала новые)
        const sortedChats = Object.entries(messagesByChat).sort((a, b) => {
            const lastMsgA = new Date(a[1][0].timestamp);
            const lastMsgB = new Date(b[1][0].timestamp);
            return lastMsgB - lastMsgA;
        });

        // Формируем HTML
        const html = sortedChats.map(([chatId, chatMessages]) => {
            const chatHtml = chatMessages.map(msg => {
                const time = new Date(msg.timestamp).toLocaleTimeString();
                return `
                <div class="message-item" data-id="${msg.id}">
                    <div class="message-header">
                        <div class="message-author">
                            <div class="avatar-placeholder">${msg.user_name.charAt(0)}</div>
                            <span>${escapeHtml(msg.user_name)}</span>
                        </div>
                        <span class="message-time">${time}</span>
                    </div>
                    <div class="message-text">${escapeHtml(msg.text)}</div>
                    <div class="message-actions">
                        <button type="button" class="btn btn-primary" onclick="showReplyForm('${msg.id}')">Ответить</button>
                    </div>
                    <div id="reply-${msg.id}" class="reply-form" style="display:none;">
                        <textarea id="text-${msg.id}" placeholder="Введите ответ..."></textarea>
                        <div class="reply-form-actions">
                            <button type="button" class="btn btn-success" onclick="sendReply('${msg.id}')">Отправить</button>
                            <button type="button" class="btn btn-secondary" onclick="hideReplyForm('${msg.id}')">Отмена</button>
                        </div>
                    </div>
                </div>
            `;
            }).join('');

            return `
            <div class="chat-group">
                <div class="chat-header">
                    <h3>${chatMessages[0].chat_name}</h3>
                    <span class="message-count">Сообщений: ${chatMessages.length}</span>
                </div>
                <div class="chat-messages">
                    ${chatHtml}
                </div>
            </div>
        `;
        }).join('');

        messagesDiv.innerHTML = html;
    } else {
        // Отображаем сообщения выбранного чата
        const html = messages.map(msg => {
            const time = new Date(msg.timestamp).toLocaleTimeString();
            return `
            <div class="message-item" data-id="${msg.id}">
                <div class="message-header">
                    <div class="message-author">
                        <div class="avatar-placeholder">${msg.user_name.charAt(0)}</div>
                        <span>${escapeHtml(msg.user_name)}</span>
                    </div>
                    <span class="message-time">${time}</span>
                </div>
                <div class="message-text">${escapeHtml(msg.text)}</div>
                <div class="message-actions">
                    <button type="button" class="btn btn-primary" onclick="showReplyForm('${msg.id}')">Ответить</button>
                </div>
                <div id="reply-${msg.id}" class="reply-form" style="display:none;">
                    <textarea id="text-${msg.id}" placeholder="Введите ответ..."></textarea>
                    <div class="reply-form-actions">
                        <button type="button" class="btn btn-success" onclick="sendReply('${msg.id}')">Отправить</button>
                        <button type="button" class="btn btn-secondary" onclick="hideReplyForm('${msg.id}')">Отмена</button>
                    </div>
                </div>
            </div>
        `;
        }).join('');

        messagesDiv.innerHTML = html;
    }
}

function escapeHtml(unsafe) {
    if (!unsafe) return '';
    return unsafe
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;")
        .replace(/'/g, "&#039;");
}

window.showReplyForm = function(messageId) {
    const form = document.getElementById(`reply-${messageId}`);
    if (form) {
        form.style.display = 'block';
        form.querySelector('textarea').focus();
    }
};

window.hideReplyForm = function(messageId) {
    const form = document.getElementById(`reply-${messageId}`);
    if (form) {
        form.style.display = 'none';
        form.querySelector('textarea').value = '';
    }
};

window.sendReply = async function(messageId) {
    const textarea = document.getElementById(`text-${messageId}`);
    const text = textarea.value.trim();

    if (!text) {
        alert('Текст ответа не может быть пустым');
        return;
    }

    if (!OPERATOR_SECRET) {
        alert('Не указан секретный ключ');
        return;
    }

    try {
        const res = await fetch('/api/reply', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'X-Operator-Secret': OPERATOR_SECRET
            },
            body: JSON.stringify({
                reply_to_message_id: messageId,
                text: text
            })
        });

        if (res.ok) {
            alert('Ответ отправлен!');
            hideReplyForm(messageId);
            textarea.value = '';
            loadMessages();
        } else {
            const data = await res.json();
            alert(`Ошибка: ${data.detail || 'Неизвестная ошибка'}`);
        }
    } catch (e) {
        alert('Ошибка сети: ' + e.message);
    }
};

// Инициализация списка чатов
function initChats() {
    if (!chatsList) return;
    
    // Получаем все чаты с сервера
    // В реальной реализации нужно добавить API endpoint для получения списка чатов
    // Пока используем заглушку
    fetch('/api/chats')
        .then(res => res.json())
        .then(chats => {
            chatsList.innerHTML = '';
            chats.forEach(chat => {
                const chatItem = document.createElement('div');
                chatItem.className = 'chat-item';
                chatItem.setAttribute('data-chat-id', chat.chat_id);
                chatItem.setAttribute('data-chat-name', chat.chat_name);
                chatItem.textContent = chat.chat_name;
                chatItem.addEventListener('click', () => selectChat(chat.chat_id, chat.chat_name));
                chatsList.appendChild(chatItem);
            });
            
            // Выбираем первый чат по умолчанию
            if (chats.length > 0) {
                selectChat(chats[0].chat_id, chats[0].chat_name);
            }
        })
        .catch(err => {
            console.error('Ошибка загрузки списка чатов:', err);
            chatsList.innerHTML = '<div class="error-message">Ошибка загрузки чатов</div>';
        });
}

// Выбор чата
function selectChat(chatId, chatName) {
    selectedChatId = chatId;
    selectedChatName = chatName;
    
    // Обновляем активный элемент в списке чатов
    document.querySelectorAll('.chat-item').forEach(item => {
        if (item.getAttribute('data-chat-id') == chatId) {
            item.classList.add('active');
        } else {
            item.classList.remove('active');
        }
    });
    
    // Обновляем заголовок
    if (currentChatIdSpan) currentChatIdSpan.textContent = chatId;
    if (currentChatNameSpan) currentChatNameSpan.textContent = chatName;
    
    // Загружаем сообщения выбранного чата
    loadMessages();
}

// Загружаем сообщения
loadMessages();

// Инициализируем список чатов
initChats();

// Добавляем кнопку ручного обновления
window.loadMessages = loadMessages;