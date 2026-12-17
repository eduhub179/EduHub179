import React, {useEffect, useMemo, useState} from 'react';
import type {FormEvent} from 'react';
import {
    addOneOffLesson,
    fetchClassTimetable,
    fetchSchoolClasses,
    formatClassName,
    getSchoolClassLabel,
    type AdminLessonDto,
    type CabinetDto,
    type SchoolClassDto,
    type TimetableCourseDto,
} from '../../api';
import {errorText} from './common';
import ClassTable, {type ClassOption} from '../ClassTable';
import MathClassSelector from '../Math/MathClassSelector';
import {
    intervalsFromSlots,
    PlaceFields,
    placeInput,
    type Place,
    timeInMinutes,
} from './LessonPlaceFields';

interface AddOneOffLessonFormProps {
    date: string;
    cabinets: CabinetDto[];
    onAdded: (lesson: AdminLessonDto) => void;
}

/** Adds a lesson to one date only (the regular timetable does not change). */
const AddOneOffLessonForm: React.FC<AddOneOffLessonFormProps> = ({date, cabinets, onAdded}) => {
    const [open, setOpen] = useState(false);
    const [classes, setClasses] = useState<SchoolClassDto[]>([]);
    const [classId, setClassId] = useState('');
    const [courses, setCourses] = useState<TimetableCourseDto[]>([]);
    const [isLoadingCourses, setIsLoadingCourses] = useState(false);
    const [periodIntervals, setPeriodIntervals] = useState<Array<{start: string; end: string}>>([]);
    const [timeSelection, setTimeSelection] = useState('0');
    const [courseId, setCourseId] = useState('');
    const [place, setPlace] = useState<Place>({date, start: '09:00', end: '09:45', cabinetId: ''});
    const [error, setError] = useState<string | null>(null);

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
    const selectedClass = classes.find((schoolClass) => schoolClass.id === classId);
    const selectedClassLabel = selectedClass ? getSchoolClassLabel(selectedClass) : '';

    const selectClass = (label: string) => {
        const nextClass = classes.find((schoolClass) => getSchoolClassLabel(schoolClass) === label);
        if (nextClass?.id === classId) {
            setError(null);
            return;
        }
        setClassId(nextClass?.id ?? '');
        setCourseId('');
        setCourses([]);
        setPeriodIntervals([]);
        setTimeSelection('0');
        setError(null);
    };

    useEffect(() => setPlace((current) => ({...current, date})), [date]);

    useEffect(() => {
        if (!open || classes.length > 0) return;
        fetchSchoolClasses()
            .then(({classes: list}) => {
                setClasses(list.filter((item) => item.is_active));
                setClassId('');
            })
            .catch((loadError: unknown) => setError(errorText(loadError)));
    }, [open, classes.length]);

    useEffect(() => {
        if (!classId) {
            setCourses([]);
            setCourseId('');
            setIsLoadingCourses(false);
            setPeriodIntervals([]);
            return;
        }
        let isCurrent = true;
        setCourses([]);
        setCourseId('');
        setIsLoadingCourses(true);
        fetchClassTimetable(classId)
            .then(({courses: list, slots}) => {
                if (!isCurrent) return;
                const intervals = intervalsFromSlots(slots);
                setCourses(list);
                setCourseId(list[0]?.id ?? '');
                setPeriodIntervals(intervals);
                setTimeSelection('0');
                if (intervals[0]) {
                    setPlace((current) => ({...current, start: intervals[0].start, end: intervals[0].end}));
                }
            })
            .catch((loadError: unknown) => {
                if (isCurrent) setError(errorText(loadError));
            })
            .finally(() => {
                if (isCurrent) setIsLoadingCourses(false);
            });
        return () => {
            isCurrent = false;
        };
    }, [classId]);

    const submit = async (event: FormEvent) => {
        event.preventDefault();
        setError(null);
        let lessonPlace = place;
        if (timeSelection === 'custom') {
            const timePattern = /^(?:[01]\d|2[0-3]):[0-5]\d$/;
            if (!timePattern.test(place.start) || !timePattern.test(place.end)) {
                setError('Укажите время в 24-часовом формате ЧЧ:ММ.');
                return;
            }
            if (timeInMinutes(place.end) <= timeInMinutes(place.start)) {
                setError('Время окончания должно быть позже времени начала.');
                return;
            }
        } else {
            const interval = periodIntervals[Number(timeSelection)];
            if (!interval) {
                setError('Для выбранного номера урока нет времени в расписании класса.');
                return;
            }
            lessonPlace = {...place, start: interval.start, end: interval.end};
        }
        try {
            onAdded(await addOneOffLesson(courseId, placeInput(lessonPlace)));
            setOpen(false);
        } catch (addError: unknown) {
            setError(errorText(addError));
        }
    };

    if (!open) {
        return (
            <div className="admin__actions admin__spaced">
                <button type="button" className="admin__secondary" onClick={() => setOpen(true)}>
                    + Добавить урок на один день
                </button>
            </div>
        );
    }

    return (
        <form className="admin__card admin__editor admin__add-lesson-form" onSubmit={(event) => void submit(event)}>
            <strong className="admin__wide">Разовый урок (постоянное расписание не меняется)</strong>
            <div className="admin__wide admin__class-picker">
                {!classId ? (
                    <>
                        <span>Класс</span>
                        <ClassTable classOptions={classOptions} onSelectClass={selectClass} />
                    </>
                ) : (
                    <MathClassSelector
                        classOptions={classOptions}
                        schoolClass={selectedClassLabel}
                        onChange={selectClass}
                    />
                )}
            </div>
            <label>
                Предмет{' '}
                <select
                    disabled={!classId || isLoadingCourses || courses.length === 0}
                    required
                    value={courseId}
                    onChange={(event) => setCourseId(event.target.value)}
                >
                    <option value="">
                        {isLoadingCourses
                            ? 'Загрузка предметов…'
                            : !classId ? 'Сначала выберите класс' : 'Выберите предмет'}
                    </option>
                    {courses.map((course) => (
                        <option key={course.id} value={course.id}>
                            {course.subject.name}{course.group_id ? ` (${formatClassName(course.target_name)})` : ''}
                        </option>
                    ))}
                </select>
            </label>
            <label>
                Номер урока (0–8)
                <select
                    value={timeSelection}
                    onChange={(event) => {
                        const selected = event.target.value;
                        setTimeSelection(selected);
                        const interval = selected === 'custom' ? undefined : periodIntervals[Number(selected)];
                        if (interval) setPlace((current) => ({...current, start: interval.start, end: interval.end}));
                    }}
                >
                    {Array.from({length: 9}, (_, number) => (
                        <option key={number} disabled={!periodIntervals[number]} value={String(number)}>
                            Урок {number}{periodIntervals[number]
                                ? ` — ${periodIntervals[number].start}–${periodIntervals[number].end}`
                                : ''}
                        </option>
                    ))}
                    <option value="custom">Другое время</option>
                </select>
            </label>
            {timeSelection === 'custom' && (
                <div className="admin__lesson-time-fields">
                    <label>
                        Начало урока (24-часовой формат)
                        <input
                            autoComplete="off"
                            inputMode="numeric"
                            maxLength={5}
                            pattern="(?:[01][0-9]|2[0-3]):[0-5][0-9]"
                            placeholder="ЧЧ:ММ"
                            required
                            type="text"
                            value={place.start}
                            onChange={(event) => setPlace({...place, start: event.target.value})}
                        />
                    </label>
                    <label>
                        Окончание урока (24-часовой формат)
                        <input
                            autoComplete="off"
                            inputMode="numeric"
                            maxLength={5}
                            pattern="(?:[01][0-9]|2[0-3]):[0-5][0-9]"
                            placeholder="ЧЧ:ММ"
                            required
                            type="text"
                            value={place.end}
                            onChange={(event) => setPlace({...place, end: event.target.value})}
                        />
                    </label>
                </div>
            )}
            <PlaceFields place={place} cabinets={cabinets} onChange={setPlace} showTimeFields={false} />
            {courses.length === 0 && classId && (
                <p className="admin__muted">У класса нет предметов — добавьте их во вкладке «Расписание».</p>
            )}
            {error && <p className="admin__error">{error}</p>}
            <div className="admin__actions">
                <button type="submit" disabled={!courseId}>Добавить</button>
                <button type="button" className="admin__secondary" onClick={() => setOpen(false)}>Отмена</button>
            </div>
        </form>
    );
};

export default AddOneOffLessonForm;
