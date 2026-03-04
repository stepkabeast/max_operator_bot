let currentChatId = null;
let ws = null;

// Подключение к WebSocket
function connectWebSocket(chatId) {
    if (ws) ws.close();

    const protocol = window.location.protocol === "https:" ? "wss://" : "ws://";
    const host = window.location.host;
    const wsUrl = `${protocol}${host}/ws/${chatId}`;

    ws = new WebSocket(wsUrl);

    ws.onopen = () => {
        console.log("WebSocket подключён к чату", chatId);
    };

    ws.onmessage = (event) => {
        const data = JSON.parse(event.data);
        if (data.type === "new_message") {
            appendMessage(data);
        }
    };

    ws.onclose = () => {
        console.log("WebSocket закрыт");
        // Попробовать переподключиться через 3 сек
        setTimeout(() => connectWebSocket(chatId), 3000);
    };
}

// Добавить сообщение в DOM
function appendMessage(msg) {
    const container = document.getElementById("chat-user");
    const div = document.createElement("div");
    div.className = "message";

    // Создаем контейнер отправителя
    const fromDiv = document.createElement("div");
    fromDiv.className = "from";
    fromDiv.textContent = msg.name || msg.from_user;

    const small = document.createElement("small");
    small.textContent = " " + new Date(msg.timestamp_ms).toLocaleTimeString();
    fromDiv.appendChild(small);

    const textDiv = document.createElement("div");
    textDiv.className = "text";

    let text = msg.text;

    text = text
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/\n/g, '<br>')
        .replace(/\*([^*]+)\*/g)
        .replace(/\_([^_]+)\_/g);

    textDiv.innerHTML = text;
    div.appendChild(fromDiv);
    div.appendChild(textDiv);
    container.appendChild(div);
    container.scrollTop = container.scrollHeight;
}

// Открыть чат
async function openChat(chatId) {
    currentChatId = chatId;
    document.getElementById("current-chat-id").value = chatId;
    document.getElementById("reply-form").style.display = "flex";

    // Загружаем историю
    const res = await fetch(`/messages/${chatId}`);
    const data = await res.json();
    const container = document.getElementById("chat-user");
    container.innerHTML = "";

    if (data.messages.length === 0) {
        container.textContent = "Нет сообщений.";
    } else {
        data.messages.forEach(appendMessage);
    }

    // Подключаемся к WebSocket
    connectWebSocket(chatId);

    loadChats(); // подсветить активный
}

// Отправка формы
document.addEventListener("DOMContentLoaded", function(){
   var replyForm = document.getElementById("reply-form");
   if (replyForm !== null) {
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
                console.error(err);
            }
        };
    } else {
        console.error("Форма с ID 'reply-form' не найдена.");
    }
});

// Загрузка списка чатов
async function loadChats() {
    const res = await fetch("/chats");
    const data = await res.json();
    const list = document.getElementById("chats");
    list.innerHTML = "";

    data.chats.forEach(chat => {
        const li = document.createElement("li");
        li.textContent = chat.user_name || `Чат ${chat.chat_id}`;
        li.onclick = () => openChat(chat.chat_id);
        if (chat.chat_id == currentChatId) li.classList.add("active");
        list.appendChild(li);
    });
}

// Старт
window.onload = () => {
    loadChats();
};