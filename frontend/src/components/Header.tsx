import React from 'react';
import { Link } from 'react-router-dom';
import { hasAdminRole, hasTeacherRole } from '../api/access';
import { useAuth } from '../auth/AuthProvider';
import { useTheme } from '../theme/ThemeProvider';
import '../css/components/Header.css';

const Header: React.FC = () => {
    const { user, logout } = useAuth();
    const {theme, toggleTheme} = useTheme();

    return (
        <header className="header">
            <div className="header__left">
                <Link to="/main" className="header__logo">
                    MyApp
                </Link>
            </div>

            <nav className="header__nav">
                <Link to="/math" className="header__link">
                    Математика
                </Link>

                <Link to="/main" className="header__link">
                    Главная
                </Link>

                {hasTeacherRole(user) && (
                    <Link to="/teacher" className="header__link">
                        Мой день
                    </Link>
                )}

                <Link to="/schedule" className="header__link">
                    Расписание
                </Link>

                {user && (
                    <Link to="/cabinets" className="header__link">
                        Кабинеты
                    </Link>
                )}

                <Link to="/games" className="header__link">
                    Игры
                </Link>

                {user ? (
                    <>
                        {hasAdminRole(user) && (
                            <Link to="/admin" className="header__link">
                                Админка
                            </Link>
                        )}
                        <Link to="/profile" className="header__link">
                            Профиль
                        </Link>
                        <button className="header__link header__logout" onClick={() => void logout()} type="button">
                            Выйти
                        </button>
                    </>
                ) : (
                    <>
                        <Link to="/login" className="header__link">
                            Вход
                        </Link>
                        <Link to="/register" className="header__link">
                            Регистрация
                        </Link>
                    </>
                )}
                <button
                    className="header__theme-toggle"
                    onClick={toggleTheme}
                    type="button"
                    role="switch"
                    aria-checked={theme === 'dark'}
                    aria-label="Тёмная тема"
                    title={`Тёмная тема: ${theme === 'dark' ? 'включена' : 'выключена'}`}
                >
                    <span className="header__theme-toggle-thumb">
                        {theme === 'dark' ? (
                            <svg viewBox="0 0 24 24" aria-hidden="true">
                                <path d="M20.2 15.1A8.5 8.5 0 0 1 8.9 3.8 8.5 8.5 0 1 0 20.2 15.1z"/>
                            </svg>
                        ) : (
                            <svg viewBox="0 0 24 24" aria-hidden="true">
                                <circle cx="12" cy="12" r="4"/>
                                <path d="M12 2v2m0 16v2M4.93 4.93l1.42 1.42m11.3 11.3 1.42 1.42M2 12h2m16 0h2M4.93 19.07l1.42-1.42m11.3-11.3 1.42-1.42"/>
                            </svg>
                        )}
                    </span>
                </button>
            </nav>
        </header>
    );
};

export default Header;