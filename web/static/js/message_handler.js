// web/static/js/message_handler.js

/**
 * Менеджер динамического обновления сообщений
 * Обеспечивает асинхронную загрузку и обновление списка сообщений
 */

class MessageManager {
    constructor() {
        this.messagesDiv = document.getElementById('messages-list');
        this.selectedChatId = null;
        this.updateInterval = null;
        this.updateIntervalMs = 5000; // По умолчанию обновление каждые 5 секунд
        this.isAutoUpdateEnabled = true;
        this.isLoading = false;
        this.lastFetchedAt = null;
        this.openReplyForms = new Map(); // Сохраняем состояние открытых форм
        this.savedReplyTexts = new Map(); // Сохраняем текст ответов
        
        // Привязываем методы к контексту
        this.loadMessages = this.loadMessages.bind(this);
        this.startAutoUpdate = this.startAutoUpdate.bind(this);
        this.stopAutoUpdate = this.stopAutoUpdate.bind(this);
    }

    /**
     * Асинхронная загрузка сообщений с сервера
     * @param {boolean} showLoading - Показывать индикатор загрузки
     * @returns {Promise<boolean>} - Успешно ли завершена загрузка
     */
    async loadMessages(showLoading = true) {
        if (this.isLoading) {
            console.log('Загрузка уже выполняется, пропускаем...');
            return false;
        }

        this.isLoading = true;
        
        if (showLoading) {
            this.showLoading();
        }

        try {
            console.log('Запрос к /api/messages...');
            let url = '/api/messages?limit=50';
            if (this.selectedChatId) {
                url += `&chat_id=${this.selectedChatId}`;
            }
            
            const controller = new AbortController();
            const timeoutId = setTimeout(() => controller.abort(), 10000); // 10 секунд таймаут

            const res = await fetch(url, {
                signal: controller.signal
            });
            clearTimeout(timeoutId);
            
            console.log('Статус ответа:', res.status);

            if (!res.ok) {
                throw new Error(`HTTP error! status: ${res.status}`);
            }

            const messages = await res.json();
            console.log('Получены сообщения:', messages);
            
            this.lastFetchedAt = new Date();
            
            if (messages.length === 0) {
                this.showEmptyMessage();
                return true;
            }

            // Проверяем наличие сообщений с is_reply = true в текущем чате
            const hasRepliedMessages = messages.filter(msg => msg.is_reply);
            console.log("Сообщения, которые уже получили ответы", hasRepliedMessages)
            
            // Фильтруем сообщения с is_reply = 0 перед обработкой
            const activeMessages = messages.filter(msg => !msg.is_reply);
            console.log("Сообщения, которые пока ждут ответы", activeMessages)

            
            // При наличии отвеченных сообщений или при первой загрузке/смене чата - полная перерисовка
            if (hasRepliedMessages || !this.messagesDiv.innerHTML || !this.selectedChatId || !this.messagesDiv.querySelector('[data-id]')) {
                this.renderMessages(activeMessages);
                console.log("Обновил список сообщений!")
            } else {
                console.log("Определяем новые сообщения")
                // Определяем новые сообщения
                const existingMessageIds = new Set();
                this.messagesDiv.querySelectorAll('[data-id]').forEach(el => {
                    existingMessageIds.add(el.dataset.id);
                });
                
                const newMessages = messages.filter(msg => !existingMessageIds.has(msg.id.toString()) && !msg.is_reply);
                
                if (newMessages.length > 0) {
                    console.log(`Найдено ${newMessages.length} новых сообщений`);
                    this.renderNewMessages(newMessages);
                } else {
                    console.log('Новых сообщений не найдено');
                }
            }
            
            return true;
        
        } catch (e) {
            if (e.name === 'AbortError') {
                console.error('Запрос прерван по таймауту');
                this.showError('Таймаут соединения');
            } else {
                console.error('Ошибка загрузки сообщений:', e);
                this.showError(`Ошибка: ${e.message}`);
            }
            return false;
        } finally {
            this.isLoading = false;
        }
    }

    /**
     * Ручное обновление сообщений
     */
    async manualUpdate() {
        // Останавливаем автоматическое обновление на короткое время
        const wasAutoUpdateEnabled = this.isAutoUpdateEnabled;
        if (wasAutoUpdateEnabled) {
            this.stopAutoUpdate();
        }
        
        // Выполняем обновление
        const success = await this.loadMessages(true);
        
        // Восстанавливаем автоматическое обновление, если оно было включено
        if (wasAutoUpdateEnabled) {
            setTimeout(() => {
                this.startAutoUpdate();
            }, 1000);
        }
        
        return success;
    }

    /**
     * Запуск автоматического обновления
     * @param {number} intervalMs - Интервал обновления в миллисекундах
     */
    startAutoUpdate(intervalMs = 5000) {
        if (this.updateInterval) {
            clearInterval(this.updateInterval);
        }
        
        this.updateIntervalMs = intervalMs;
        this.updateInterval = setInterval(async () => {
            await this.loadMessages(false); // Не показываем индикатор при автообновлении
        }, intervalMs);
        
        this.isAutoUpdateEnabled = true;
        console.log(`Автоматическое обновление запущено с интервалом ${intervalMs}мс`);
    }

    /**
     * Остановка автоматического обновления
     */
    stopAutoUpdate() {
        if (this.updateInterval) {
            clearInterval(this.updateInterval);
            this.updateInterval = null;
        }
        this.isAutoUpdateEnabled = false;
        console.log('Автоматическое обновление остановлено');
    }

    /**
     * Переключение состояния автоматического обновления
     */
    toggleAutoUpdate() {
        if (this.isAutoUpdateEnabled) {
            this.stopAutoUpdate();
            return false;
        } else {
            this.startAutoUpdate(this.updateIntervalMs);
            return true;
        }
    }

    /**
     * Установка выбранного чата
     * @param {number} chatId - ID чата
     * @param {string} chatName - Название чата
     */
    selectChat(chatId, chatName) {
        this.selectedChatId = chatId;
        // При смене чата всегда выполняем полную перезагрузку
        this.manualUpdate();
    }

    /**
     * Отображение индикатора загрузки
     */
    showLoading() {
        if (!this.messagesDiv) return;
        this.messagesDiv.innerHTML = '<div class="loading">Загрузка сообщений...</div>';
    }

    /**
     * Отображение сообщения об ошибке
     * @param {string} message - Текст ошибки
     */
    showError(message) {
        if (!this.messagesDiv) return;
        this.messagesDiv.innerHTML = `<div class="error-message">${this.escapeHtml(message)}</div>`;
    }

    /**
     * Отображение сообщения о пустом списке
     */
    showEmptyMessage() {
        if (!this.messagesDiv) return;
        this.messagesDiv.innerHTML = '<div class="empty-message">Нет сообщений</div>';
    }

    /**
     * Рендеринг новых сообщений через prepend, сохраняя состояние существующих DOM-элементов
     * @param {Array} newMessages - Массив новых сообщений
     */
    renderNewMessages(newMessages) {
        // Сортируем новые сообщения по убыванию времени (сначала новые)
        const sortedNewMessages = newMessages.sort((a, b) => new Date(a.timestamp) - new Date(b.timestamp));
        // Фильтруем отвеченные сообщения перед рендерингом
        const messagesToRender = sortedNewMessages.filter(msg => !msg.is_reply);

        if (!this.messagesDiv || messagesToRender.length === 0) return;

        // Группируем новые сообщения по chat_id только если не выбран конкретный чат
        if (!this.selectedChatId) {
            const newMessagesByChat = {};
            newMessages.forEach(msg => {
                if (!newMessagesByChat[msg.chat_id]) {
                    newMessagesByChat[msg.chat_id] = [];
                }
                newMessagesByChat[msg.chat_id].push(msg);
            });

            // Сортируем чаты по последнему сообщению (сначала новые)
            const sortedChats = Object.entries(newMessagesByChat).sort((a, b) => {
                const lastMsgA = new Date(a[1][0].timestamp);
                const lastMsgB = new Date(b[1][0].timestamp);
                return lastMsgB - lastMsgA;
            });

            // Добавляем новые чаты и сообщения
            sortedChats.forEach(([chatId, chatMessages]) => {
                const chatGroup = this.messagesDiv.querySelector(`.chat-group[data-chat-id='${chatId}']`);
                
                if (chatGroup) {
                    // Чат уже существует, добавляем новые сообщения в начало
                    const chatMessagesContainer = chatGroup.querySelector('.chat-messages');
                    const chatHtml = messagesToRender.map(msg => {
                        const time = new Date(msg.timestamp).toLocaleTimeString();
                        const repliedBadge = msg.is_reply ? '<span class="replied-badge">Отвечен</span>' : '';
                        const replyButton = msg.is_reply ? '' : `<button type="button" class="btn btn-primary" onclick="window.messageManager.showReplyForm('${msg.id}')">Ответить</button>`;
                        const replyForm = msg.is_reply ? '' : `
                        <div id="reply-${msg.id}" class="reply-form" style="display:none;">
                            <textarea id="text-${msg.id}" placeholder="Введите ответ..."></textarea>
                            <div class="reply-form-actions">
                                <button type="button" class="btn btn-success" onclick="window.messageManager.sendReply('${msg.id}')">Отправить</button>
                                <button type="button" class="btn btn-secondary" onclick="window.messageManager.hideReplyForm('${msg.id}')">Отмена</button>
                            </div>
                        </div>`;
                        return `
                    <div class="message-item" data-id="${msg.id}">
                        <div class="message-header">
                            <div class="message-author">
                                <div class="avatar-placeholder">${msg.user_name.charAt(0)}</div>
                                <span>${this.escapeHtml(msg.user_name)}</span>
                            </div>
                            <span class="message-time">${time}</span>
                        </div>
                        <div class="message-text">${this.escapeHtml(msg.text)}</div>
                        ${repliedBadge}
                        <div class="message-actions">
                            ${replyButton}
                        </div>
                        ${replyForm}
                    </div>`;
                    }).join('');
                    
                    chatMessagesContainer.insertAdjacentHTML('beforeend', chatHtml);
                    
                    // Обновляем счетчик сообщений
                    const messageCount = chatGroup.querySelector('.message-count');
                    if (messageCount) {
                        messageCount.textContent = `Сообщений: ${chatMessagesContainer.children.length}`;
                    }
                } else {
                    // Создаем новый чат-группу
                    const chatHtml = messagesToRender.map(msg => {
                        const time = new Date(msg.timestamp).toLocaleTimeString();
                        const repliedBadge = msg.is_reply ? '<span class="replied-badge">Отвечен</span>' : '';
                        const replyButton = msg.is_reply ? '' : `<button type="button" class="btn btn-primary" onclick="window.messageManager.showReplyForm('${msg.id}')">Ответить</button>`;
                        const replyForm = msg.is_reply ? '' : `
                        <div id="reply-${msg.id}" class="reply-form" style="display:none;">
                            <textarea id="text-${msg.id}" placeholder="Введите ответ..."></textarea>
                            <div class="reply-form-actions">
                                <button type="button" class="btn btn-success" onclick="window.messageManager.sendReply('${msg.id}')">Отправить</button>
                                <button type="button" class="btn btn-secondary" onclick="window.messageManager.hideReplyForm('${msg.id}')">Отмена</button>
                            </div>
                        </div>`;
                        return `
                    <div class="message-item" data-id="${msg.id}">
                        <div class="message-header">
                            <div class="message-author">
                                <div class="avatar-placeholder">${msg.user_name.charAt(0)}</div>
                                <span>${this.escapeHtml(msg.user_name)}</span>
                            </div>
                            <span class="message-time">${time}</span>
                        </div>
                        <div class="message-text">${this.escapeHtml(msg.text)}</div>
                        ${repliedBadge}
                        <div class="message-actions">
                            ${replyButton}
                        </div>
                        ${replyForm}
                    </div>`;
                    }).join('');

                    const newChatGroup = document.createElement('div');
                    newChatGroup.className = 'chat-group';
                    newChatGroup.dataset.chatId = chatId;
                    newChatGroup.innerHTML = `
                <div class="chat-header">
                    <h3>${this.escapeHtml(chatMessages[0].chat_name)}</h3>
                    <span class="message-count">Сообщений: ${chatMessages.length}</span>
                </div>
                <div class="chat-messages">
                    ${chatHtml}
                </div>
            `;
                    
                    this.messagesDiv.appendChild(newChatGroup);
                }
            });
        } else {
            // Отображаем новые сообщения выбранного чата
            const html = newMessages.map(msg => {
                const time = new Date(msg.timestamp).toLocaleTimeString();
                return `
            <div class="message-item" data-id="${msg.id}">
                <div class="message-header">
                    <div class="message-author">
                        <div class="avatar-placeholder">${msg.user_name.charAt(0)}</div>
                        <span>${this.escapeHtml(msg.user_name)}</span>
                    </div>
                    <span class="message-time">${time}</span>
                </div>
                <div class="message-text">${this.escapeHtml(msg.text)}</div>
                <div class="message-actions">
                    <button type="button" class="btn btn-primary" onclick="window.messageManager.showReplyForm('${msg.id}')">Ответить</button>
                </div>
                <div id="reply-${msg.id}" class="reply-form" style="display:none;">
                    <textarea id="text-${msg.id}" placeholder="Введите ответ..."></textarea>
                    <div class="reply-form-actions">
                        <button type="button" class="btn btn-success" onclick="window.messageManager.sendReply('${msg.id}')">Отправить</button>
                        <button type="button" class="btn btn-secondary" onclick="window.messageManager.hideReplyForm('${msg.id}')">Отмена</button>
                    </div>
                </div>
            </div>
        `;
            }).join('');

            this.messagesDiv.insertAdjacentHTML('beforeend', html);
        }
    }

    /**
     * Полная перерисовка сообщений (используется при первой загрузке или смене чата)
     * @param {Array} messages - Массив сообщений
     */
    renderMessages(messages) {
        // Сортируем сообщения по убыванию времени (сначала новые)
        const sortedMessages = messages.sort((a, b) => new Date(a.timestamp) - new Date(b.timestamp));
        // Фильтруем отвеченные сообщения перед рендерингом
        const messagesToRender = sortedMessages.filter(msg => !msg.is_reply);

        // Сохраняем состояние открытых форм перед перерисовкой
        const openForms = new Map();
        document.querySelectorAll('.reply-form').forEach(form => {
            const messageId = form.id.replace('reply-', '');
            const textarea = document.getElementById(`text-${messageId}`);
            if (textarea && form.style.display !== 'none') {
                openForms.set(messageId, textarea.value);
            }
        });
        
        if (!this.messagesDiv) return;

        // Группируем сообщения по chat_id только если не выбран конкретный чат
        if (!this.selectedChatId && messages.length > 0) {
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
                const chatHtml = messagesToRender.map(msg => {
                    const time = new Date(msg.timestamp).toLocaleTimeString();
                    return `
                <div class="message-item" data-id="${msg.id}">
                    <div class="message-header">
                        <div class="message-author">
                            <div class="avatar-placeholder">${msg.user_name.charAt(0)}</div>
                        <span>${this.escapeHtml(msg.user_name)}</span>
                        </div>
                        <span class="message-time">${time}</span>
                    </div>
                    <div class="message-text">${this.escapeHtml(msg.text)}</div>
                    <div class="message-actions">
                        <button type="button" class="btn btn-primary" onclick="window.messageManager.showReplyForm('${msg.id}')">Ответить</button>
                    </div>
                    <div id="reply-${msg.id}" class="reply-form" style="display:none;">
                        <textarea id="text-${msg.id}" placeholder="Введите ответ..."></textarea>
                        <div class="reply-form-actions">
                            <button type="button" class="btn btn-success" onclick="window.messageManager.sendReply('${msg.id}')">Отправить</button>
                            <button type="button" class="btn btn-secondary" onclick="window.messageManager.hideReplyForm('${msg.id}')">Отмена</button>
                        </div>
                    </div>
                </div>
            `;
                }).join('');

                return `
            <div class="chat-group" data-chat-id="${chatId}">
                <div class="chat-header">
                    <h3>${this.escapeHtml(chatMessages[0].chat_name)}</h3>
                    <span class="message-count">Сообщений: ${chatMessages.length}</span>
                </div>
                <div class="chat-messages">
                    ${chatHtml}
                </div>
            </div>
        `;
            }).join('');

            this.messagesDiv.innerHTML = html;
        } else {
            // Отображаем сообщения выбранного чата
            const html = messagesToRender.map(msg => {
                const time = new Date(msg.timestamp).toLocaleTimeString();
                const repliedBadge = msg.is_reply ? '<span class="replied-badge">Отвечен</span>' : '';
                const replyButton = msg.is_reply ? '' : `<button type="button" class="btn btn-primary" onclick="window.messageManager.showReplyForm('${msg.id}')">Ответить</button>`;
                const replyForm = msg.is_reply ? '' : `
                <div id="reply-${msg.id}" class="reply-form" style="display:none;">
                    <textarea id="text-${msg.id}" placeholder="Введите ответ..."></textarea>
                    <div class="reply-form-actions">
                        <button type="button" class="btn btn-success" onclick="window.messageManager.sendReply('${msg.id}')">Отправить</button>
                        <button type="button" class="btn btn-secondary" onclick="window.messageManager.hideReplyForm('${msg.id}')">Отмена</button>
                    </div>
                </div>`;
                return `
            <div class="message-item" data-id="${msg.id}">
                <div class="message-header">
                    <div class="message-author">
                        <div class="avatar-placeholder">${msg.user_name.charAt(0)}</div>
                        <span>${this.escapeHtml(msg.user_name)}</span>
                    </div>
                    <span class="message-time">${time}</span>
                </div>
                <div class="message-text">${this.escapeHtml(msg.text)}</div>
                ${repliedBadge}
                <div class="message-actions">
                    ${replyButton}
                </div>
                ${replyForm}
            </div>`;
            }).join('');

            this.messagesDiv.innerHTML = html;
        }

        // Восстанавливаем состояние открытых форм
        openForms.forEach((text, messageId) => {
            const form = document.getElementById(`reply-${messageId}`);
            const textarea = document.getElementById(`text-${messageId}`);
            if (form && textarea) {
                form.style.display = 'block';
                textarea.value = text;
            }
        });
    }

    /**
     * Показ формы ответа при нажатии на кнопку 'Ответить'
     */
    showReplyForm(messageId) {
        const replyForm = document.getElementById(`reply-${messageId}`);
        if (replyForm) {
            replyForm.style.display = 'block';
            const textInput = document.getElementById(`text-${messageId}`);
            if (textInput) {
                textInput.focus();
            }
        }
    }

    /**
     * Скрытие формы ответа при нажатии на кнопку 'Отмена'
     */
    hideReplyForm(messageId) {
        const replyForm = document.getElementById(`reply-${messageId}`);
        if (replyForm) {
            replyForm.style.display = 'none';
        }
    }

    /**
     * Отправка ответа оператора при нажатии на кнопку 'Отправить'
     */
    async sendReply(messageId) {
        const textInput = document.getElementById(`text-${messageId}`);
        if (!textInput || !textInput.value.trim()) return;

        const replyData = {
            reply_to_message_id: messageId,
            text: textInput.value.trim(),
            chat_id: this.selectedChatId,
            operator_secret: window.OPERATOR_SECRET
        };

        try {
            const response = await fetch('/api/reply', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    'X-Operator-Secret': window.OPERATOR_SECRET
                },
                body: JSON.stringify(replyData)
            });

            if (response.ok) {
                this.hideReplyForm(messageId);
                textInput.value = '';
                // Обновляем список сообщений
                await this.loadMessages();
            } else {
                const error = await response.json();
                alert(`Ошибка при отправке ответа: ${error.error || 'Неизвестная ошибка'}`);
            }
        } catch (error) {
            console.error('Ошибка при отправке ответа:', error);
            alert('Ошибка при отправке ответа. Проверьте соединение с сервером.');
        }
    }

    /**
     * Экранирование HTML-символов
     * @param {string} unsafe - Текст для экранирования
     * @returns {string} - Экранированный текст
     */
    escapeHtml(unsafe) {
        if (!unsafe) return '';
        return unsafe
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")
            .replace(/>/g, "&gt;")
            .replace(/"/g, "&quot;")
            .replace(/'/g, "&#039;");
    }
}

// Экспортируем глобально для доступа из других скриптов
window.MessageManager = MessageManager;