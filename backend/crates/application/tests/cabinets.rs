//! Integration tests for `CabinetService` (free cabinets) against PostgreSQL.
//!
//! Run from `backend/` with `DATABASE_URL` set (role needs CREATEDB):
//!     cargo test -p application --test cabinets

use std::sync::Arc;

use application::use_cases::cabinets::CabinetService;
use chrono::{NaiveDate, NaiveTime};
use domain::entities::cabinet::OccupationKind;
use domain::entities::user::User;
use domain::errors::DomainError;
use domain::value_objects::role::UserRole;
use infrastructure::postgres::{CabinetRepositoryPg, ScheduleWeekRepositoryPg};
use sqlx::PgPool;
use uuid::Uuid;

/// Tuesday of the week of 2026-10-19 (published).
const TUESDAY: &str = "2026-10-20";

struct World {
    service: CabinetService,
    pool: PgPool,
    student: User,
}

async fn exec(pool: &PgPool, sql: &str, ids: &[Uuid]) {
    let mut query = sqlx::query(sql);
    for id in ids {
        query = query.bind(*id);
    }
    query.execute(pool).await.unwrap();
}

fn date(raw: &str) -> NaiveDate {
    NaiveDate::parse_from_str(raw, "%Y-%m-%d").unwrap()
}

fn t(raw: &str) -> NaiveTime {
    NaiveTime::parse_from_str(raw, "%H:%M").unwrap()
}

async fn cabinet(pool: &PgPool, number: i32) -> Uuid {
    let id = Uuid::new_v4();
    sqlx::query("INSERT INTO cabinets (cabinet_id, number) VALUES ($1, $2)")
        .bind(id)
        .bind(number)
        .execute(pool)
        .await
        .unwrap();
    id
}

/// A lesson of 2027б on Tuesday at `start`–`end`; `template_cabinet` on the template,
/// `own_cabinet` on the instance.
async fn lesson(
    pool: &PgPool,
    lesson_id: Uuid,
    start: &str,
    end: &str,
    template_cabinet: Option<Uuid>,
    own_cabinet: Option<Uuid>,
    status: &str,
) {
    let template = Uuid::new_v4();
    sqlx::query(
        "INSERT INTO lesson_templates (template_id, lesson_id, day, start_time, end_time, cabinet_id)
         VALUES ($1, $2, 'tue', $3::time, $4::time, $5)",
    )
    .bind(template)
    .bind(lesson_id)
    .bind(start)
    .bind(end)
    .bind(template_cabinet)
    .execute(pool)
    .await
    .unwrap();
    sqlx::query(
        "INSERT INTO lesson_instances (instance_id, template_id, week_start_date, lesson_date, status, cabinet_id)
         VALUES ($1, $2, '2026-10-19', $3::date, $4::lesson_instance_status, $5)",
    )
    .bind(Uuid::new_v4())
    .bind(template)
    .bind(TUESDAY)
    .bind(status)
    .bind(own_cabinet)
    .execute(pool)
    .await
    .unwrap();
}

async fn seed(pool: PgPool) -> (World, [Uuid; 4]) {
    let class_id = Uuid::new_v4();
    exec(&pool, "INSERT INTO classes (class_id, graduation_year, letter) VALUES ($1, 2027, 'б')", &[class_id]).await;
    let (algebra, physics) = (Uuid::new_v4(), Uuid::new_v4());
    exec(&pool, "INSERT INTO subjects (subject_id, name) VALUES ($1, 'Алгебра'), ($2, 'Физика')", &[algebra, physics]).await;
    let (algebra_lesson, physics_lesson) = (Uuid::new_v4(), Uuid::new_v4());
    exec(&pool, "INSERT INTO lessons (lesson_id, class_id, subject_id) VALUES ($1, $2, $3)", &[algebra_lesson, class_id, algebra]).await;
    exec(&pool, "INSERT INTO lessons (lesson_id, class_id, subject_id) VALUES ($1, $2, $3)", &[physics_lesson, class_id, physics]).await;
    exec(&pool, "INSERT INTO schedule_weeks (week_start_date, status) VALUES ('2026-10-19', 'published')", &[]).await;

    let c305 = cabinet(&pool, 305).await;
    let c412 = cabinet(&pool, 412).await;
    let c414 = cabinet(&pool, 414).await;
    let c201 = cabinet(&pool, 201).await;

    // 305: algebra 09:00–09:45 (cabinet from the template).
    lesson(&pool, algebra_lesson, "09:00", "09:45", Some(c305), None, "scheduled").await;
    // 412 on the template, but this week moved to 414: 414 is taken, 412 is free.
    lesson(&pool, physics_lesson, "11:00", "11:45", Some(c412), Some(c414), "scheduled").await;
    // 201: a cancelled lesson does not take the room.
    lesson(&pool, physics_lesson, "09:00", "09:45", Some(c201), None, "cancelled").await;

    let student_id = Uuid::new_v4();
    sqlx::query("INSERT INTO users (user_id, login, role, last_name, first_name, class_id) VALUES ($1, 's27b_test', 'student', 'Тест', 'Ученик', $2)")
        .bind(student_id)
        .bind(class_id)
        .execute(&pool)
        .await
        .unwrap();
    let student =
        User::try_new(student_id, "s27b_test".into(), UserRole::Student, "Тест".into(), "Ученик".into(), None, Some(class_id)).unwrap();

    let service = CabinetService::new(
        Arc::new(CabinetRepositoryPg::new(pool.clone())),
        Arc::new(ScheduleWeekRepositoryPg::new(pool.clone())),
    );
    (World { service, pool, student }, [c305, c412, c414, c201])
}

fn numbers(free: &[application::use_cases::cabinets::FreeCabinet]) -> Vec<i32> {
    free.iter().map(|f| f.cabinet.number).collect()
}

#[sqlx::test(migrations = "../../migrations")]
async fn free_during_a_lesson_and_free_until(pool: PgPool) {
    let (w, _) = seed(pool).await;

    let first_lesson = w.service.free_cabinets(&w.student, date(TUESDAY), t("09:00"), t("09:45"), None).await.unwrap();
    assert_eq!(numbers(&first_lesson), vec![201, 412, 414], "305 is taken; the cancelled lesson frees 201");
    let until: Vec<_> = first_lesson.iter().map(|f| f.free_until.map(|x| x.to_string())).collect();
    // 414 is taken at 11:00 (the moved lesson), the rest are free to the end of the day.
    assert_eq!(until, vec![None, None, Some("11:00:00".to_string())]);

    let third_lesson = w.service.free_cabinets(&w.student, date(TUESDAY), t("11:00"), t("11:45"), None).await.unwrap();
    assert_eq!(numbers(&third_lesson), vec![201, 305, 412], "414 holds the moved lesson, 412 is free");

    let fourth_floor = w.service.free_cabinets(&w.student, date(TUESDAY), t("09:00"), t("09:45"), Some(4)).await.unwrap();
    assert_eq!(numbers(&fourth_floor), vec![412, 414]);
}

#[sqlx::test(migrations = "../../migrations")]
async fn events_take_cabinets_too(pool: PgPool) {
    let (w, [_, c412, _, _]) = seed(pool).await;
    let organizer = w.student.id;
    sqlx::query(
        "INSERT INTO events (title, start_time, end_time, cabinet_id, organizer_id, created_by)
         VALUES ('Лекция', '2026-10-20 13:00+03', '2026-10-20 14:30+03', $1, $2, $2)",
    )
    .bind(c412)
    .bind(organizer)
    .execute(&w.pool)
    .await
    .unwrap();

    let at_one = w.service.free_cabinets(&w.student, date(TUESDAY), t("13:10"), t("13:55"), None).await.unwrap();
    assert!(!numbers(&at_one).contains(&412), "the lecture takes 412");

    let morning = w.service.free_cabinets(&w.student, date(TUESDAY), t("09:00"), t("09:45"), None).await.unwrap();
    let c412_until = morning.iter().find(|f| f.cabinet.number == 412).unwrap().free_until;
    assert_eq!(c412_until, Some(t("13:00")), "free until the lecture, Moscow time");

    let day = w.service.cabinet_day(&w.student, 412, date(TUESDAY)).await.unwrap();
    assert_eq!(day.occupations.len(), 1);
    assert_eq!(day.occupations[0].kind, OccupationKind::Event { title: "Лекция".into() });
}

#[sqlx::test(migrations = "../../migrations")]
async fn a_cabinet_day_lists_lessons_in_time_order(pool: PgPool) {
    let (w, _) = seed(pool).await;

    let day = w.service.cabinet_day(&w.student, 414, date(TUESDAY)).await.unwrap();

    assert_eq!(day.occupations.len(), 1);
    assert_eq!(day.occupations[0].start, t("11:00"));
    assert_eq!(
        day.occupations[0].kind,
        OccupationKind::Lesson { subject: "Физика".into(), target: "2027б".into() }
    );
    let unknown = w.service.cabinet_day(&w.student, 999, date(TUESDAY)).await;
    assert_eq!(unknown.unwrap_err(), DomainError::CabinetNotFound);
}

#[sqlx::test(migrations = "../../migrations")]
async fn no_week_no_answer_and_bad_times_are_refused(pool: PgPool) {
    let (w, _) = seed(pool).await;

    // The next week is not made: every room would look free, so it is an error.
    let next_week = w.service.free_cabinets(&w.student, date("2026-10-27"), t("09:00"), t("09:45"), None).await;
    assert_eq!(next_week.unwrap_err(), DomainError::ScheduleWeekNotFound);

    let backwards = w.service.free_cabinets(&w.student, date(TUESDAY), t("10:00"), t("09:00"), None).await;
    assert_eq!(backwards.unwrap_err(), DomainError::InvalidLessonTemplateTime);
}
