import React from 'react';
import Homework from "./Homework.tsx";
import AgentChat from "./AgentChat.tsx";
import {type ScheduleItem} from '../types/ScheduleTypes.ts';
import '../css/components/MainContent.css';

interface MainContentProps {
    selectedLesson: ScheduleItem | null;
    onCloseLesson: () => void;
    /** Called with the lesson after its homework changed (e.g. a file was attached). */
    onLessonUpdated?: (lesson: ScheduleItem) => void;
}

/** Same limit as the backend (`MAX_FILE_SIZE`): reject early instead of uploading 100+ MB for nothing. */

const MainContent: React.FC<MainContentProps> = ({selectedLesson, onCloseLesson, onLessonUpdated}) => {
    if (selectedLesson) {
        return (
            <main className="main-content main-content--homework">
            <Homework selectedLesson={selectedLesson} onCloseLesson={onCloseLesson}
                         onLessonUpdated={onLessonUpdated}/>
            </main>
                )
    } else {
        return (
            <>
                <main className="main-content main-content--agent-chat">
                    <AgentChat/>
                </main>
            </>
        );
    }
};

export default MainContent;