import React, {createContext, useContext, useEffect, useLayoutEffect, useMemo, useState} from 'react';

type Theme = 'light' | 'dark';

interface ThemeContextValue {
    theme: Theme;
    toggleTheme: () => void;
}

const THEME_STORAGE_KEY = 'eduhub-theme';
const ThemeContext = createContext<ThemeContextValue | null>(null);

const getInitialTheme = (): Theme => {
    const savedTheme = window.localStorage.getItem(THEME_STORAGE_KEY);
    if (savedTheme === 'light' || savedTheme === 'dark') return savedTheme;
    return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
};

export const ThemeProvider: React.FC<React.PropsWithChildren> = ({children}) => {
    const [theme, setTheme] = useState<Theme>(getInitialTheme);

    useLayoutEffect(() => {
        document.documentElement.dataset.theme = theme;
    }, [theme]);

    useEffect(() => {
        const mediaQuery = window.matchMedia('(prefers-color-scheme: dark)');
        const updateFromSystem = (event: MediaQueryListEvent) => {
            if (!window.localStorage.getItem(THEME_STORAGE_KEY)) {
                setTheme(event.matches ? 'dark' : 'light');
            }
        };

        mediaQuery.addEventListener('change', updateFromSystem);
        return () => mediaQuery.removeEventListener('change', updateFromSystem);
    }, []);

    const value = useMemo<ThemeContextValue>(() => ({
        theme,
        toggleTheme: () => {
            const nextTheme = theme === 'dark' ? 'light' : 'dark';
            window.localStorage.setItem(THEME_STORAGE_KEY, nextTheme);
            setTheme(nextTheme);
        },
    }), [theme]);

    return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>;
};

export const useTheme = (): ThemeContextValue => {
    const context = useContext(ThemeContext);
    if (!context) throw new Error('useTheme must be used within ThemeProvider');
    return context;
};
