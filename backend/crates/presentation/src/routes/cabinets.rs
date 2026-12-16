//! Free cabinets for any logged-in user: which rooms are free at a time, one room's day.
//! Rules live in `CabinetService`; errors are worded in Russian for the page.

use application::use_cases::cabinets::{CabinetDay, CabinetService, FreeCabinet};
use axum::{
    extract::{Path, Query, State},
    http::{HeaderMap, StatusCode},
    Json,
};
use chrono::{NaiveDate, NaiveTime};
use domain::{
    entities::cabinet::{Cabinet, CabinetOccupation, OccupationKind},
    errors::DomainError,
};
use serde::{Deserialize, Serialize};

use crate::router::{require_authenticated_user, ApiError, AppState};

#[derive(Debug, Serialize)]
pub struct CabinetResponse {
    pub number: i32,
    pub floor: i32,
    pub description: Option<String>,
    pub capacity: Option<i32>,
}

impl From<Cabinet> for CabinetResponse {
    fn from(cabinet: Cabinet) -> Self {
        Self {
            floor: cabinet.number / 100,
            number: cabinet.number,
            description: cabinet.description,
            capacity: cabinet.capacity,
        }
    }
}

#[derive(Debug, Serialize)]
pub struct FreeCabinetResponse {
    #[serde(flatten)]
    pub cabinet: CabinetResponse,
    /// `HH:MM` of the next occupation that day; null = free to the end of the day.
    pub free_until: Option<String>,
}

#[derive(Debug, Serialize)]
pub struct OccupationResponse {
    /// `HH:MM`.
    pub start: String,
    pub end: String,
    /// lesson | event
    pub kind: &'static str,
    /// Lesson: subject; event: its title.
    pub title: String,
    /// Lesson: class ("2027б") or group; event: null.
    pub target: Option<String>,
}

#[derive(Debug, Serialize)]
pub struct CabinetDayResponse {
    pub cabinet: CabinetResponse,
    pub occupations: Vec<OccupationResponse>,
}

#[derive(Debug, Deserialize)]
pub struct FreeQuery {
    pub date: String,
    pub from: String,
    pub to: String,
    #[serde(default)]
    pub floor: Option<i32>,
}

#[derive(Debug, Deserialize)]
pub struct DayQuery {
    pub date: String,
}

fn hhmm(time: NaiveTime) -> String {
    time.format("%H:%M").to_string()
}

fn occupation_response(occupation: CabinetOccupation) -> OccupationResponse {
    let (kind, title, target) = match occupation.kind {
        OccupationKind::Lesson { subject, target } => ("lesson", subject, Some(target)),
        OccupationKind::Event { title } => ("event", title, None),
    };
    OccupationResponse {
        start: hhmm(occupation.start),
        end: hhmm(occupation.end),
        kind,
        title,
        target,
    }
}

fn bad_input(message: &str) -> ApiError {
    ApiError {
        status: StatusCode::UNPROCESSABLE_ENTITY,
        message: message.to_string(),
    }
}

fn parse_date(raw: &str) -> Result<NaiveDate, ApiError> {
    NaiveDate::parse_from_str(raw.trim(), "%Y-%m-%d").map_err(|_| bad_input("Неверная дата"))
}

fn parse_time(raw: &str) -> Result<NaiveTime, ApiError> {
    NaiveTime::parse_from_str(raw.trim(), "%H:%M").map_err(|_| bad_input("Неверное время"))
}

fn cabinet_error(error: DomainError) -> ApiError {
    let (status, message) = match error {
        DomainError::ScheduleWeekNotFound => (
            StatusCode::NOT_FOUND,
            "Расписание на эту неделю ещё не составлено, занятость кабинетов неизвестна",
        ),
        DomainError::CabinetNotFound => (StatusCode::NOT_FOUND, "Такого кабинета нет"),
        DomainError::InvalidLessonTemplateTime => {
            (StatusCode::UNPROCESSABLE_ENTITY, "Время окончания должно быть позже начала")
        }
        DomainError::UserIsInactive => (StatusCode::FORBIDDEN, "Аккаунт отключён"),
        _ => (StatusCode::INTERNAL_SERVER_ERROR, "Ошибка сервера. Попробуйте позже"),
    };
    ApiError {
        status,
        message: message.to_string(),
    }
}

fn service(state: &AppState) -> Result<&CabinetService, ApiError> {
    state.cabinet_service.as_deref().ok_or_else(|| ApiError {
        status: StatusCode::INTERNAL_SERVER_ERROR,
        message: "Cabinet service not initialized".to_string(),
    })
}

/// `GET /api/cabinets/free?date=YYYY-MM-DD&from=HH:MM&to=HH:MM[&floor=4]` — cabinets
/// nobody takes during `[from, to)`, by number.
pub async fn free_cabinets_handler(
    State(state): State<AppState>,
    headers: HeaderMap,
    Query(query): Query<FreeQuery>,
) -> Result<Json<Vec<FreeCabinetResponse>>, ApiError> {
    let user = require_authenticated_user(&state, &headers).await?;
    let date = parse_date(&query.date)?;
    let (from, to) = (parse_time(&query.from)?, parse_time(&query.to)?);
    let free = service(&state)?
        .free_cabinets(&user, date, from, to, query.floor)
        .await
        .map_err(cabinet_error)?;
    Ok(Json(
        free.into_iter()
            .map(|FreeCabinet { cabinet, free_until }| FreeCabinetResponse {
                cabinet: cabinet.into(),
                free_until: free_until.map(hhmm),
            })
            .collect(),
    ))
}

/// `GET /api/cabinets/:number/day?date=YYYY-MM-DD` — what takes the cabinet that day.
pub async fn cabinet_day_handler(
    State(state): State<AppState>,
    Path(number): Path<i32>,
    headers: HeaderMap,
    Query(query): Query<DayQuery>,
) -> Result<Json<CabinetDayResponse>, ApiError> {
    let user = require_authenticated_user(&state, &headers).await?;
    let date = parse_date(&query.date)?;
    let CabinetDay { cabinet, occupations } = service(&state)?
        .cabinet_day(&user, number, date)
        .await
        .map_err(cabinet_error)?;
    Ok(Json(CabinetDayResponse {
        cabinet: cabinet.into(),
        occupations: occupations.into_iter().map(occupation_response).collect(),
    }))
}
