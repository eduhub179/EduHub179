import type {AdminLessonDto, LessonChangeInput} from '../../api';

export interface LessonDraft {
    cancelled: boolean;
    cabinetId: string;
    substituteId: string;
    note: string;
}

export const draftOf = (lesson: AdminLessonDto): LessonDraft => ({
    cancelled: lesson.status === 'cancelled',
    cabinetId: lesson.cabinet?.id ?? '',
    substituteId: lesson.substitute_teacher?.id ?? '',
    note: lesson.note ?? '',
});

/** Only changed fields are sent, so a save cannot overwrite unrelated lesson data. */
export const changeOf = (lesson: AdminLessonDto, draft: LessonDraft): LessonChangeInput => {
    const before = draftOf(lesson);
    const change: LessonChangeInput = {};
    if (draft.cancelled !== before.cancelled) change.status = draft.cancelled ? 'cancelled' : 'scheduled';
    if (draft.cabinetId !== before.cabinetId) change.cabinet_id = draft.cabinetId || null;
    if (draft.substituteId !== before.substituteId) change.substitute_teacher_id = draft.substituteId || null;
    if (draft.note.trim() !== before.note) change.note = draft.note.trim() || null;
    return change;
};
