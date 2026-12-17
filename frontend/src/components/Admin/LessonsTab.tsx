import React, {useEffect, useMemo, useState} from 'react';
import type {FormEvent} from 'react';
import {
    createCabinet,
    fetchAdminLessons,
    fetchAdminUsers,
    fetchCabinets,
    fetchClassTimetable,
    fetchSchoolClasses,
    formatClassName,
    getSchoolClassLabel,
    updateAdminLesson,
    type AdminLessonDto,
    type AdminUserDto,
    type CabinetDto,
    type SchoolClassDto,
} from '../../api';
import {errorText, formatDay, isoDate, staffOnly} from './common';
import AddOneOffLessonForm from './AddOneOffLessonForm';
import LessonsList from './LessonsList';
import {changeOf, draftOf, type LessonDraft} from './lessonAdminUtils';
import ClassTable, {type ClassOption} from '../ClassTable';
import MathClassSelector from '../Math/MathClassSelector';
import {addDays, mondayOf} from '../../hooks/useSchedule';

const LessonsTab: React.FC = () => {
    const [date, setDate] = useState(() => isoDate(new Date()));
    const [classes, setClasses] = useState<SchoolClassDto[]>([]);
    const [selectedClassId, setSelectedClassId] = useState('');
    const [classLoadError, setClassLoadError] = useState<string | null>(null);
    const [lessons, setLessons] = useState<AdminLessonDto[] | null>(null);
    const [teachers, setTeachers] = useState<AdminUserDto[]>([]);
    const [cabinets, setCabinets] = useState<CabinetDto[]>([]);
    const [loadError, setLoadError] = useState<string | null>(null);
    const [editing, setEditing] = useState<{id: string; draft: LessonDraft} | null>(null);
    const [saveError, setSaveError] = useState<string | null>(null);
    const [busy, setBusy] = useState(false);
    const [newCabinet, setNewCabinet] = useState({number: '', description: ''});
    const [cabinetMessage, setCabinetMessage] = useState<string | null>(null);
    const [message, setMessage] = useState<string | null>(null);
    const [reloadTick, setReloadTick] = useState(0);

    const classOptions = useMemo<ClassOption[]>(
        () => classes.map((schoolClass) => {
            const label = getSchoolClassLabel(schoolClass);
            return {
                grade: Number.parseInt(label, 10),
                letter: schoolClass.letter.toLocaleUpperCase('ru-RU'),
                label,
                value: label,
            };
        }),
        [classes],
    );
    const selectedClass = classes.find((schoolClass) => schoolClass.id === selectedClassId);
    const selectedClassLabel = selectedClass ? getSchoolClassLabel(selectedClass) : '';

    useEffect(() => {
        fetchSchoolClasses()
            .then(({classes: list}) => setClasses(list.filter((schoolClass) => schoolClass.is_active)))
            .catch((error: unknown) => setClassLoadError(errorText(error, 'Не удалось загрузить список классов.')));

        Promise.all([
            fetchAdminUsers({role: 'teacher'}),
            fetchAdminUsers({role: 'admin'}),
            fetchCabinets(),
        ])
            .then(([teacherList, adminList, cabinetList]) => {
                setTeachers(staffOnly([...teacherList.users, ...adminList.users]));
                setCabinets(cabinetList);
            })
            .catch((error: unknown) => setLoadError(errorText(error)));
    }, []);

    useEffect(() => {
        if (!selectedClassId) {
            setLessons(null);
            return;
        }

        let isCurrent = true;
        setLessons(null);
        setLoadError(null);
        setEditing(null);
        const weekStart = mondayOf(date);
        const weekDates = Array.from({length: 6}, (_, index) => addDays(weekStart, index));
        Promise.all([
            fetchClassTimetable(selectedClassId),
            Promise.all(weekDates.map((weekDate) => fetchAdminLessons(weekDate))),
        ])
            .then(([timetable, dailyLessons]) => {
                if (!isCurrent) return;
                const targets = new Set(timetable.courses.map((course) => course.target_name));
                setLessons(dailyLessons.flat().filter((lesson) => targets.has(lesson.target_name)));
            })
            .catch((error: unknown) => {
                if (!isCurrent) return;
                setLessons([]);
                setLoadError(errorText(error));
            });
        return () => {
            isCurrent = false;
        };
    }, [date, reloadTick, selectedClassId]);

    const save = async (lesson: AdminLessonDto, draft: LessonDraft) => {
        const change = changeOf(lesson, draft);
        if (Object.keys(change).length === 0) {
            setEditing(null);
            return;
        }
        setBusy(true);
        setSaveError(null);
        try {
            const updated = await updateAdminLesson(lesson.id, change);
            setLessons((current) => (current ?? []).map((item) => (item.id === updated.id ? updated : item)));
            setEditing(null);
        } catch (error: unknown) {
            setSaveError(errorText(error));
        } finally {
            setBusy(false);
        }
    };

    const toggleCancelled = async (lesson: AdminLessonDto) => {
        setBusy(true);
        setSaveError(null);
        try {
            const updated = await updateAdminLesson(lesson.id, {
                status: lesson.status === 'cancelled' ? 'scheduled' : 'cancelled',
            });
            setLessons((current) => (current ?? []).map((item) => (item.id === updated.id ? updated : item)));
            setMessage(null);
        } catch (error: unknown) {
            setMessage(null);
            setLoadError(`${lesson.subject_name}: ${errorText(error)}`);
        } finally {
            setBusy(false);
        }
    };

    const addCabinet = async (event: FormEvent) => {
        event.preventDefault();
        setCabinetMessage(null);
        try {
            const cabinet = await createCabinet(Number(newCabinet.number), newCabinet.description.trim() || null);
            setCabinets((current) => [...current, cabinet].sort((a, b) => a.number - b.number));
            setNewCabinet({number: '', description: ''});
            setCabinetMessage(`Кабинет ${cabinet.number} добавлен.`);
        } catch (error: unknown) {
            setCabinetMessage(errorText(error));
        }
    };

    return (
        <section>
            <div className="admin__toolbar">
                <strong>Неделя с {formatDay(mondayOf(date))}</strong>
                <div className="admin__class-picker">
                    {!selectedClassId ? (
                        <>
                            <span>Класс</span>
                            <ClassTable
                                classOptions={classOptions}
                                onSelectClass={(label) => {
                                    const nextClass = classes.find((schoolClass) => getSchoolClassLabel(schoolClass) === label);
                                    if (nextClass) setSelectedClassId(nextClass.id);
                                }}
                            />
                        </>
                    ) : (
                        <MathClassSelector
                            classOptions={classOptions}
                            schoolClass={selectedClassLabel}
                            onChange={(label) => {
                                const nextClass = classes.find((schoolClass) => getSchoolClassLabel(schoolClass) === label);
                                if (nextClass) setSelectedClassId(nextClass.id);
                            }}
                        />
                    )}
                </div>
            </div>

            {message && <p className="admin__success">{message}</p>}
            <AddOneOffLessonForm
                date={date}
                cabinets={cabinets}
                onAdded={(lesson) => {
                    setMessage(
                        `Добавлен урок «${lesson.subject_name}» (${formatClassName(lesson.target_name)}) ${formatDay(lesson.date)}, ${lesson.start_time}.`,
                    );
                    setDate(lesson.date);
                    setReloadTick((current) => current + 1);
                }}
            />
            {classLoadError && <p className="admin__error">{classLoadError}</p>}
            {loadError && <p className="admin__error">{loadError}</p>}
            {selectedClassId && lessons === null && <p className="admin__muted">Загрузка расписания…</p>}
            {lessons !== null && lessons.length === 0 && !loadError && (
                <p className="admin__muted">На этой неделе уроков нет.</p>
            )}

            {lessons !== null && selectedClassId && (
                <LessonsList
                    lessons={lessons}
                    teachers={teachers}
                    cabinets={cabinets}
                    editing={editing}
                    saveError={saveError}
                    busy={busy}
                    onDraftChange={(id, draft) => setEditing({id, draft})}
                    onSave={(lesson, draft) => void save(lesson, draft)}
                    onCancelEdit={() => setEditing(null)}
                    onStartEdit={(lesson) => {
                        setSaveError(null);
                        setEditing({id: lesson.id, draft: draftOf(lesson)});
                    }}
                    onToggleCancelled={(lesson) => void toggleCancelled(lesson)}
                />
            )}

            <form className="admin__card admin__inline-form" onSubmit={(event) => void addCabinet(event)}>
                <span>Нет нужного кабинета?</span>
                <input
                    type="number"
                    min={100}
                    max={999}
                    required
                    placeholder="номер"
                    value={newCabinet.number}
                    onChange={(event) => setNewCabinet({...newCabinet, number: event.target.value})}
                />
                <input
                    placeholder="описание (необязательно)"
                    value={newCabinet.description}
                    onChange={(event) => setNewCabinet({...newCabinet, description: event.target.value})}
                />
                <button type="submit">Добавить кабинет</button>
                {cabinetMessage && <span className="admin__muted">{cabinetMessage}</span>}
            </form>
        </section>
    );
};

export default LessonsTab;
