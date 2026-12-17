import { StrictMode } from "react";
// import { createRoot } from "react-dom/client";
import ReactDOM from 'react-dom/client';
import { BrowserRouter, Routes, Route, Navigate } from "react-router-dom";
import SchedulePage from "./pages/SchedulePage.tsx";
import MainPage from "./pages/MainPage.tsx";
import RegisterPage from "./pages/RegisterPage.tsx";
import LoginPage from "./pages/LoginPage.tsx";
import ProfilePage from "./pages/ProfilePage.tsx";
import MathPage from "./pages/MathPage.tsx";
import PlusnikPage from "./pages/PlusnikPage.tsx";
import CourseMaterialsPage from "./pages/CourseMaterialsPage.tsx";
import AdminPage from "./pages/AdminPage.tsx";
import TeacherDayPage from "./pages/TeacherDayPage.tsx";
import CabinetsPage from "./pages/CabinetsPage.tsx";
import GamesPage from "./pages/GamesPage.tsx";
import { AuthProvider } from "./auth/AuthProvider.tsx";
import ErrorBoundary from "./components/ErrorBoundary.tsx";
import { ThemeProvider } from "./theme/ThemeProvider.tsx";

const root = ReactDOM.createRoot(
    document.getElementById('root') as HTMLElement
);

root.render(
    <StrictMode>
        <ErrorBoundary>
        <BrowserRouter>
            <ThemeProvider>
                <AuthProvider>
                    <Routes>
                        <Route path="/main/*" element={<MainPage />} />
                        <Route path="/schedule" element={<SchedulePage />} />
                        <Route path="/teacher" element={<TeacherDayPage />} />
                        <Route path="/cabinets" element={<CabinetsPage />} />
                        <Route path="/register" element={<RegisterPage />} />
                        <Route path="/login" element={<LoginPage />} />
                        <Route path="/profile" element={<ProfilePage />} />
                        <Route path="/math" element={<MathPage />} />
                        <Route path="/math/:schoolClass" element={<MathPage />} />
                        <Route path="/plusnik/:topic" element={<PlusnikPage />} />
                        <Route path="/courses/:lessonId/materials" element={<CourseMaterialsPage />} />
                        <Route path="/admin/*" element={<AdminPage />} />
                        <Route path="/games" element={<GamesPage />} />

                        {/* Если открыть "/" — отправляем на главную */}
                        <Route path="/" element={<Navigate to="/main" replace />} />
                    </Routes>
                </AuthProvider>
            </ThemeProvider>
        </BrowserRouter>
        </ErrorBoundary>
    </StrictMode>
);