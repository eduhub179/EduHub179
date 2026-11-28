import React, {useRef, useState} from 'react';
import '../css/components/AgentChat.css';

interface ChatMessage {
    id: number;
    role: 'user' | 'assistant';
    text: string;
}

const BASIC_QUESTIONS = [
    'расписание на завтра',
    'дз на завтра',
];

const AgentChat: React.FC = () => {
    const [messages, setMessages] = useState<ChatMessage[]>([]);
    const [draft, setDraft] = useState('');
    const fileInputRef = useRef<HTMLInputElement>(null);

    const sendMessage = (text: string) => {
        const trimmed = text.trim();
        if (!trimmed) return;

        const now = Date.now();
        setMessages((current) => [
            ...current,
            {id: now, role: 'user', text: trimmed},
            {
                id: now + 1,
                role: 'assistant',
                text: 'Запрос принят. Интеграция с агентом будет подключена позже.',
            },
        ]);
        setDraft('');
    };

    const handleSubmit = (event: React.FormEvent) => {
        event.preventDefault();
        sendMessage(draft);
    };

    const handleKeyDown = (event: React.KeyboardEvent<HTMLTextAreaElement>) => {
        if (event.key === 'Enter' && !event.shiftKey) {
            event.preventDefault();
            sendMessage(draft);
        }
    };

    return (
        <div className="agent-chat">
            <div className="agent-chat__conversation">
                {messages.length === 0 ? (
                    <div className="agent-chat__welcome">
                        <h1>Чем могу помочь?</h1>
                        <p>Задайте вопрос или выберите один из вариантов</p>
                    </div>
                ) : (
                    <div className="agent-chat__messages" aria-live="polite">
                        {messages.map((message) => (
                            <div className={`agent-chat__message agent-chat__message--${message.role}`} key={message.id}>
                                <div className="agent-chat__message-bubble">{message.text}</div>
                            </div>
                        ))}
                    </div>
                )}
            </div>

            <div className="agent-chat__composer-wrap">
                <div className="agent-chat__quick-questions" aria-label="Быстрые вопросы">
                    {BASIC_QUESTIONS.map((question) => (
                        <button
                            key={question}
                            type="button"
                            onClick={() => sendMessage(question)}
                        >
                            {question}
                        </button>
                    ))}
                </div>
                <form className="agent-chat__composer" onSubmit={handleSubmit}>
                    <textarea
                        value={draft}
                        onChange={(event) => setDraft(event.target.value)}
                        onKeyDown={handleKeyDown}
                        placeholder="Спросите о чём угодно"
                        aria-label="Сообщение агенту"
                        rows={1}
                    />
                    <div className="agent-chat__composer-actions">
                        <button
                            className="agent-chat__attach"
                            type="button"
                            aria-label="Прикрепить файл"
                            title="Прикрепить файл"
                            onClick={() => fileInputRef.current?.click()}
                        >
                            <svg viewBox="0 0 24 24" aria-hidden="true">
                                <path d="M12 5v14M5 12h14"/>
                            </svg>
                        </button>
                        <input
                            ref={fileInputRef}
                            className="agent-chat__file-input"
                            type="file"
                            aria-hidden="true"
                            tabIndex={-1}
                        />
                        <button
                            className="agent-chat__send"
                            type="submit"
                            aria-label="Отправить"
                            title="Отправить"
                            disabled={!draft.trim()}
                        >
                            <svg viewBox="0 0 24 24" aria-hidden="true">
                                <path d="M12 19V5M6.5 10.5L12 5l5.5 5.5"/>
                            </svg>
                        </button>
                    </div>
                </form>
                <p className="agent-chat__notice">Агент может ошибаться. Проверяйте важную информацию.</p>
            </div>
        </div>
    );
};

export default AgentChat;
