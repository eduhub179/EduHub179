import React, {useMemo} from 'react';
import type {AdminLessonDto, AdminUserDto, CabinetDto} from '../../api';
import FullScheduleTable from '../Schedule/ScheduleTable';
import type {DaySchedule, ScheduleItem} from '../../types/ScheduleTypes';
import {formatClassName} from '../../api';
import {CabinetPicker} from './LessonPlaceFields';
import type {LessonDraft} from './lessonAdminUtils';

const WEEKDAYS = ['Понедельник', 'Вторник', 'Среда', 'Четверг', 'Пятница', 'Суббота'];

interface EditingLesson {
    id: string;
    draft: LessonDraft;
}

interface LessonsListProps {
    lessons: AdminLessonDto[];
    teachers: AdminUserDto[];
    cabinets: CabinetDto[];
    editing: EditingLesson | null;
    saveError: string | null;
    busy: boolean;
    onDraftChange: (lessonId: string, draft: LessonDraft) => void;
    onSave: (lesson: AdminLessonDto, draft: LessonDraft) => void;
    onCancelEdit: () => void;
    onStartEdit: (lesson: AdminLessonDto) => void;
    onToggleCancelled: (lesson: AdminLessonDto) => void;
}

const LessonsList: React.FC<LessonsListProps> = ({
    lessons,
    teachers,
    cabinets,
    editing,
    saveError,
    busy,
    onDraftChange,
    onSave,
    onCancelEdit,
    onStartEdit,
    onToggleCancelled,
}) => {
    const lessonsById = useMemo(() => new Map(lessons.map((lesson) => [lesson.id, lesson])), [lessons]);
    const days = useMemo<DaySchedule[]>(() => {
        const startTimes = [...new Set(lessons.map(({start_time}) => start_time))].sort();
        const lessonNumbers = new Map(startTimes.map((start, index) => [start, index + 1]));
        const lessonsByWeekday = new Map<string, ScheduleItem[]>();

        for (const lesson of lessons) {
            const date = new Date(`${lesson.date}T12:00:00`);
            const weekdayIndex = (date.getDay() + 6) % 7;
            const weekday = WEEKDAYS[weekdayIndex];
            if (!weekday) continue;

            const dayLessons = lessonsByWeekday.get(weekday) ?? [];
            dayLessons.push({
                id: lesson.id,
                date: lesson.date,
                startTime: lesson.start_time,
                endTime: lesson.end_time,
                lessonNumber: lessonNumbers.get(lesson.start_time) ?? 1,
                title: lesson.subject_name,
                teachers: lesson.substitute_teacher
                    ? [lesson.substitute_teacher.name]
                    : lesson.teachers.map((teacher) => teacher.name),
                targetName: formatClassName(lesson.target_name),
                cabinet: lesson.cabinet ? String(lesson.cabinet.number) : null,
                cancelled: lesson.status === 'cancelled',
                note: lesson.note,
                substituted: Boolean(lesson.substitute_teacher),
                extra: lesson.is_extra,
            });
            lessonsByWeekday.set(weekday, dayLessons);
        }

        return WEEKDAYS.map((name) => ({
            name,
            shortName: name.slice(0, 2),
            items: (lessonsByWeekday.get(name) ?? []).sort((a, b) => a.startTime.localeCompare(b.startTime)),
        }));
    }, [lessons]);

    const selectedLesson = editing ? lessonsById.get(editing.id) : undefined;

    return (
        <>
            <FullScheduleTable
                daysOverride={days}
                selectedClass="admin"
                onLessonSelect={(item) => {
                    const lesson = lessonsById.get(String(item.id));
                    if (lesson) onStartEdit(lesson);
                }}
                renderLessonActions={(item) => {
                    const lesson = lessonsById.get(String(item.id));
                    if (!lesson) return null;
                    return (
                        <>
                            <button
                                type="button"
                                className={lesson.status === 'cancelled' ? 'admin__secondary' : 'admin__danger-outline'}
                                disabled={busy}
                                onClick={() => onToggleCancelled(lesson)}
                            >
                                {lesson.status === 'cancelled' ? 'Вернуть' : 'Отменить'}
                            </button>
                            <button
                                type="button"
                                className="admin__secondary"
                                onClick={() => onStartEdit(lesson)}
                            >
                                Изменить
                            </button>
                        </>
                    );
                }}
            />
            {selectedLesson && editing && (
                <form
                    className="admin__card admin__editor"
                    onSubmit={(event) => {
                        event.preventDefault();
                        onSave(selectedLesson, editing.draft);
                    }}
                >
                    <strong className="admin__wide">Изменить: {selectedLesson.subject_name}</strong>
                    <label>
                        <input
                            type="checkbox"
                            checked={editing.draft.cancelled}
                            onChange={(event) =>
                                onDraftChange(selectedLesson.id, {...editing.draft, cancelled: event.target.checked})
                            }
                        />{' '}
                        Урок отменён
                    </label>
                    <div className="admin__wide">
                        <span>Кабинет</span>
                        <CabinetPicker
                            cabinetId={editing.draft.cabinetId}
                            cabinets={cabinets}
                            onChange={(cabinetId) =>
                                onDraftChange(selectedLesson.id, {...editing.draft, cabinetId})
                            }
                        />
                    </div>
                    <label>
                        Замена{' '}
                        <select
                            value={editing.draft.substituteId}
                            onChange={(event) =>
                                onDraftChange(selectedLesson.id, {...editing.draft, substituteId: event.target.value})
                            }
                        >
                            <option value="">нет</option>
                            {teachers.map((teacher) => (
                                <option key={teacher.id} value={teacher.id}>
                                    {teacher.last_name} {teacher.first_name}
                                </option>
                            ))}
                        </select>
                    </label>
                    <label className="admin__grow">
                        Заметка для учеников{' '}
                        <input
                            value={editing.draft.note}
                            maxLength={500}
                            placeholder="например, «в актовом зале»"
                            onChange={(event) =>
                                onDraftChange(selectedLesson.id, {...editing.draft, note: event.target.value})
                            }
                        />
                    </label>
                    {saveError && <p className="admin__error">{saveError}</p>}
                    <div className="admin__actions">
                        <button type="submit" disabled={busy}>Сохранить</button>
                        <button type="button" className="admin__secondary" onClick={onCancelEdit}>
                            Отмена
                        </button>
                    </div>
                </form>
            )}
        </>
    );
};

export default LessonsList;
