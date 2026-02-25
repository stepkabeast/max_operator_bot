// web/static/script.js

const OPERATOR_SECRET = prompt("Введите секретный ключ оператора:");
const messagesDiv = document.getElementById('messages-list');
const toastDiv = document.getElementById('toast');

function showToast(text, isError = false) {
    toastDiv.textContent = text;
    toastDiv.style.backgroundColor = isError ? '#f44336' : '#333';
    toastDiv.className = 'toast show';
    setTimeout(() => { toastDiv.className = 'toast'; }, 3000);
}

async function loadMessages() {
    try {
        const res = await fetch('/api/messages');
        const messages = await res.json();
        renderMessages(messages);
    } catch (e) {
        showToast('Ошибка загрузки сообщений', true);
    }
}

function renderMessages(messages) {
    if (!messagesDiv) return;

    messagesDiv.innerHTML = messages.map(msg => `
        <div class="message" data-id="${msg.id}">
            <strong>${escapeHtml(msg.user_name)}</strong> [${new Date(msg.timestamp).toLocaleTimeString()}]: 
            ${escapeHtml(msg.text)}
            <button type="button" onclick="showReplyForm('${msg.id}')">Ответить</button>
            <div id="reply-${msg.id}" class="reply-form" style="display:none;">
                <textarea id="text-${msg.id}" placeholder="Введите ответ..."></textarea>
                <button type="button" onclick="sendReply('${msg.id}')">Отправить</button>
                <button type="button" onclick="hideReplyForm('${msg.id}')">Отмена</button>
            </div>
        </div>
    `).join('');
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
    event?.preventDefault();
    const form = document.getElementById(`reply-${messageId}`);
    if (form) {
        form.style.display = 'block';
        form.querySelector('textarea').focus();
    }
};

window.hideReplyForm = function(messageId) {
    event?.preventDefault();
    const form = document.getElementById(`reply-${messageId}`);
    if (form) {
        form.style.display = 'none';
        form.querySelector('textarea').value = '';
    }
};

window.sendReply = async function(messageId) {
    event?.preventDefault();

    const textarea = document.getElementById(`text-${messageId}`);
    const text = textarea.value.trim();

    if (!text) {
        showToast('Текст ответа не может быть пустым', true);
        return;
    }

    if (!OPERATOR_SECRET) {
        showToast('Не указан секретный ключ', true);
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
            showToast('Ответ отправлен!');
            hideReplyForm(messageId);
            textarea.value = '';
            // После отправки обновляем сообщения
            loadMessages();
        } else {
            const data = await res.json();
            showToast(`Ошибка: ${data.detail || 'Неизвестная ошибка'}`, true);
        }
    } catch (e) {
        showToast('Ошибка сети', true);
    }
};

// Заглушка для favicon
const link = document.createElement('link');
link.rel = 'icon';
link.href = 'data:image/x-icon;base64,AAABAAEAEBACAAEAAQCwAAAAFgAAACgAAAAQAAAAIAAAAAEAAQAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAP///wAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA';
document.head.appendChild(link);

// Первая загрузка
loadMessages();
