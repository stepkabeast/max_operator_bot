// web/static/script.js

// Импортируем MessageManager
import './js/message_handler.js';

// Функция для получения секретного ключа оператора с временным хранением
function getOperatorSecret() {
    const STORAGE_KEY = 'operator_secret';
    const TIMESTAMP_KEY = 'operator_secret_timestamp';
    const EXPIRY_MINUTES = 30;
    
    // Проверяем наличие ключа в sessionStorage
    const storedSecret = sessionStorage.getItem(STORAGE_KEY);
    const storedTimestamp = sessionStorage.getItem(TIMESTAMP_KEY);
    
    // Проверяем актуальность ключа
    if (storedSecret && storedTimestamp) {
        const now = new Date().getTime();
        const timestamp = parseInt(storedTimestamp);
        const diffMinutes = (now - timestamp) / (1000 * 60);
        
        if (diffMinutes < EXPIRY_MINUTES) {
            console.log('Используем сохраненный ключ оператора');
            return storedSecret;
        } else {
            // Ключ устарел, удаляем его
            sessionStorage.removeItem(STORAGE_KEY);
            sessionStorage.removeItem(TIMESTAMP_KEY);
            console.log('Ключ оператора устарел, запрашиваем новый');
        }
    }
    
    // Запрашиваем ключ у пользователя
    const secret = prompt("Введите секретный ключ оператора:");
    
    if (secret) {
        // Сохраняем ключ и время его получения
        sessionStorage.setItem(STORAGE_KEY, secret);
        sessionStorage.setItem(TIMESTAMP_KEY, new Date().getTime().toString());
        console.log('Ключ оператора сохранен на 30 минут');
    }
    
    return secret;
}

// Получаем секретный ключ оператора
window.OPERATOR_SECRET = getOperatorSecret();
const chatsList = document.getElementById('chatsList');
const currentChatIdSpan = document.getElementById('currentChatId');
const currentChatNameSpan = document.getElementById('currentChatName');

// Создаем экземпляр менеджера сообщений
const messageManager = new MessageManager();
window.messageManager = messageManager; // Делаем доступным глобально

// Инициализация автообновления
function initAutoUpdate() {
    const autoUpdateToggle = document.getElementById('autoUpdateToggle');
    const refreshStatus = document.getElementById('refreshStatus');
    
    if (autoUpdateToggle) {
        autoUpdateToggle.addEventListener('change', () => {
            const isEnabled = messageManager.toggleAutoUpdate();
            autoUpdateToggle.checked = isEnabled;
            
            if (isEnabled) {
                refreshStatus.textContent = 'Автообновление включено';
            } else {
                refreshStatus.textContent = 'Автообновление выключено';
            }
        });
    }
    
    // Инициализация начального состояния
    if (messageManager.isAutoUpdateEnabled && autoUpdateToggle) {
        autoUpdateToggle.checked = true;
    }
    
    // Обновляем статус каждые 2 секунды
    setInterval(() => {
        if (messageManager.lastFetchedAt && refreshStatus) {
            const secondsAgo = Math.floor((Date.now() - messageManager.lastFetchedAt.getTime()) / 1000);
            refreshStatus.textContent = `Последнее обновление: ${secondsAgo}с назад`;
        }
    }, 2000);
}

// Инициализация списка чатов
function initChats() {
    if (!chatsList) return;
    
    // Получаем все чаты с сервера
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
    messageManager.selectChat(chatId, chatName);
    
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
}

// Инициализация
initChats();
initAutoUpdate();

// Запускаем начальную загрузку
messageManager.loadMessages();
