// web/static/script.js

const OPERATOR_SECRET = prompt("Введите секретный ключ оператора:");
const messagesDiv = document.getElementById('messages-list');

async function loadMessages() {
    try {
        console.log('Запрос к /api/messages...');
        const res = await fetch('/api/messages?limit=50');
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

    messagesDiv.innerHTML = messages.map(msg => {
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
    `}).join('');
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

// Загружаем сообщения
loadMessages();

// Добавляем кнопку ручного обновления
window.loadMessages = loadMessages;