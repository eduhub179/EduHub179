import React, {useEffect, useMemo, useState} from 'react';
import {Link} from 'react-router-dom';
import {
    errorText,
    fetchCabinetDay,
    fetchFreeCabinets,
    formatClassName,
    type CabinetDayDto,
    type FreeCabinetDto,
} from '../api';
import {useAuth} from '../auth/AuthProvider';
import Header from '../components/Header';
import {LESSON_TIMES} from '../constants/lessonTimes';
import {getLocalDate} from '../hooks/useSchedule';
import '../css/index.css';
import '../css/CabinetsPage.css';

/** `null` = right now; otherwise the lesson number (index in `LESSON_TIMES`). */
type When = number | null;

const pad = (value: number) => String(value).padStart(2, '0');
const hhmm = (date: Date) => `${pad(date.getHours())}:${pad(date.getMinutes())}`;

/** `[from, to)` asked for: a lesson's bells, or "now" as a one-minute window. */
const interval = (when: When): {from: string; to: string} => {
    if (when !== null) return {from: LESSON_TIMES[when].start, to: LESSON_TIMES[when].end};
    const now = new Date();
    const next = new Date(now.getTime() + 60_000);
    return {from: hhmm(now), to: hhmm(next) > hhmm(now) ? hhmm(next) : '23:59'};
};

const dayTitle = new Intl.DateTimeFormat('ru-RU', {weekday: 'short', day: 'numeric', month: 'long'});

/** Free cabinets at a lesson (or now) on a day, by floor; a click shows the room's day. */
const CabinetsPage: React.FC = () => {
    const {user} = useAuth();
    const today = getLocalDate(new Date());
    const [date, setDate] = useState(today);
    const [when, setWhen] = useState<When>(null);
    const [floor, setFloor] = useState<number | null>(null);
    const [free, setFree] = useState<FreeCabinetDto[]>([]);
    const [isLoading, setIsLoading] = useState(false);
    const [error, setError] = useState<string | null>(null);
    const [opened, setOpened] = useState<CabinetDayDto | null>(null);
    const [dayError, setDayError] = useState<string | null>(null);

    // "Now" only makes sense today.
    const effectiveWhen: When = when === null && date !== today ? 0 : when;

    useEffect(() => {
        if (!user) return;
        let isCurrent = true;
        const {from, to} = interval(effectiveWhen);
        setIsLoading(true);
        setError(null);
        fetchFreeCabinets(date, from, to)
            .then((cabinets) => isCurrent && setFree(cabinets))
            .catch((loadError: unknown) => {
                if (isCurrent) {
                    setFree([]);
                    setError(errorText(loadError, 'Не удалось найти свободные кабинеты.'));
                }
            })
            .finally(() => isCurrent && setIsLoading(false));
        return () => {
            isCurrent = false;
        };
    }, [user, date, effectiveWhen]);

    const floors = useMemo(() => [...new Set(free.map((cabinet) => cabinet.floor))].sort((a, b) => a - b), [free]);
    const shown = free.filter((cabinet) => floor === null || cabinet.floor === floor);
    const byFloor = useMemo(() => {
        const groups = new Map<number, FreeCabinetDto[]>();
        for (const cabinet of shown) {
            groups.set(cabinet.floor, [...(groups.get(cabinet.floor) ?? []), cabinet]);
        }
        return [...groups.entries()].sort(([a], [b]) => a - b);
    }, [shown]);

    const openCabinet = async (number: number) => {
        setDayError(null);
        try {
            setOpened(await fetchCabinetDay(number, date));
        } catch (openError) {
            setOpened(null);
            setDayError(errorText(openError, 'Не удалось загрузить занятость кабинета.'));
        }
    };

    useEffect(() => {
        if (!opened) return;
        const close = (event: KeyboardEvent) => event.key === 'Escape' && setOpened(null);
        window.addEventListener('keydown', close);
        return () => window.removeEventListener('keydown', close);
    }, [opened]);

    const {from, to} = interval(effectiveWhen);
    const title = dayTitle.format(new Date(`${date}T00:00:00`));

    return (
        <>
            <Header/>
            <main className="cabinets">
                <h1>Свободные кабинеты</h1>

                {!user ? (
                    <p>Войдите в аккаунт, чтобы искать свободные кабинеты. <Link to="/login">Вход</Link></p>
                ) : (
                    <>
                        <div className="cabinets__controls">
                            <label className="cabinets__date">
                                <span>День</span>
                                <input
                                    onChange={(event) => event.target.value && setDate(event.target.value)}
                                    type="date"
                                    value={date}
                                />
                            </label>
                            <div className="cabinets__chips" role="group" aria-label="Время">
                                {date === today && (
                                    <button
                                        aria-pressed={effectiveWhen === null}
                                        className="cabinets__chip"
                                        onClick={() => setWhen(null)}
                                        type="button"
                                    >
                                        Сейчас
                                    </button>
                                )}
                                {LESSON_TIMES.map((lesson, index) => (
                                    <button
                                        aria-pressed={effectiveWhen === index}
                                        className="cabinets__chip"
                                        key={lesson.start}
                                        onClick={() => setWhen(index)}
                                        title={`${lesson.start} – ${lesson.end}`}
                                        type="button"
                                    >
                                        {index + 1} урок
                                    </button>
                                ))}
                            </div>
                        </div>

                        <p className="cabinets__summary">
                            {title.charAt(0).toLocaleUpperCase('ru-RU') + title.slice(1)}
                            {' · '}
                            {effectiveWhen === null ? `сейчас, ${from}` : `${effectiveWhen + 1} урок, ${from} – ${to}`}
                            {!isLoading && !error && ` · свободно: ${shown.length}`}
                        </p>

                        {floors.length > 1 && (
                            <div className="cabinets__chips" role="group" aria-label="Этаж">
                                <button
                                    aria-pressed={floor === null}
                                    className="cabinets__chip"
                                    onClick={() => setFloor(null)}
                                    type="button"
                                >
                                    Все этажи
                                </button>
                                {floors.map((number) => (
                                    <button
                                        aria-pressed={floor === number}
                                        className="cabinets__chip"
                                        key={number}
                                        onClick={() => setFloor(number)}
                                        type="button"
                                    >
                                        {number} этаж
                                    </button>
                                ))}
                            </div>
                        )}

                        {dayError && <p className="cabinets__error" role="alert">{dayError}</p>}
                        {isLoading ? (
                            <p className="cabinets__muted">Ищем свободные кабинеты…</p>
                        ) : error ? (
                            <p className="cabinets__error" role="alert">{error}</p>
                        ) : !shown.length ? (
                            <p className="cabinets__muted">В это время свободных кабинетов нет.</p>
                        ) : (
                            byFloor.map(([floorNumber, cabinets]) => (
                                <section className="cabinets__floor" key={floorNumber}>
                                    <h2>{floorNumber} этаж</h2>
                                    <div className="cabinets__grid">
                                        {cabinets.map((cabinet) => (
                                            <button
                                                className="cabinets__card"
                                                key={cabinet.number}
                                                onClick={() => void openCabinet(cabinet.number)}
                                                type="button"
                                            >
                                                <span className="cabinets__number">{cabinet.number}</span>
                                                <span className="cabinets__until">
                                                    {cabinet.free_until ? `до ${cabinet.free_until}` : 'до конца дня'}
                                                </span>
                                                {(cabinet.description || cabinet.capacity) && (
                                                    <span className="cabinets__note">
                                                        {[cabinet.description, cabinet.capacity && `${cabinet.capacity} мест`]
                                                            .filter(Boolean)
                                                            .join(' · ')}
                                                    </span>
                                                )}
                                            </button>
                                        ))}
                                    </div>
                                </section>
                            ))
                        )}
                    </>
                )}
            </main>

            {opened && (
                <div className="cabinets__overlay" onClick={() => setOpened(null)}>
                    <div
                        aria-label={`Кабинет ${opened.cabinet.number}`}
                        aria-modal="true"
                        className="cabinets__dialog"
                        onClick={(event) => event.stopPropagation()}
                        role="dialog"
                    >
                        <button
                            aria-label="Закрыть"
                            className="cabinets__close"
                            onClick={() => setOpened(null)}
                            type="button"
                        >
                            ×
                        </button>
                        <h2>Кабинет {opened.cabinet.number}</h2>
                        <p className="cabinets__muted">{title}</p>
                        {opened.occupations.length ? (
                            <ul className="cabinets__day">
                                {opened.occupations.map((item) => (
                                    <li key={`${item.start}-${item.title}-${item.target ?? ''}`}>
                                        <span className="cabinets__time">{item.start} – {item.end}</span>
                                        <span>
                                            {item.title}
                                            {item.target && ` · ${formatClassName(item.target)}`}
                                            {item.kind === 'event' && ' (мероприятие)'}
                                        </span>
                                    </li>
                                ))}
                            </ul>
                        ) : (
                            <p>В этот день кабинет свободен весь день.</p>
                        )}
                    </div>
                </div>
            )}
        </>
    );
};

export default CabinetsPage;
