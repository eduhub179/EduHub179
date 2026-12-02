import React, {useState} from 'react';
import '../css/index.css';
import Schedule from '../components/Schedule/Schedule.tsx';
import MainContent from '../components/MainContent.tsx';
import Header from '../components/Header.tsx';
import type {ScheduleItem} from '../types/ScheduleTypes.ts';

const MainPage: React.FC = () => {
    const [selectedLesson, setSelectedLesson] = useState<ScheduleItem | null>(null);

    return (
        <>
            <Header/>
            <div className="app-container">
                <div className="sidebar">
                    <Schedule onLessonSelect={setSelectedLesson}/>
                </div>
                <div className="main-content-wrapper">
                    <MainContent
                        selectedLesson={selectedLesson}
                        onCloseLesson={() => setSelectedLesson(null)}
                        onLessonUpdated={setSelectedLesson}
                    />
                </div>
            </div>
        </>
    );
};

export default MainPage;