//! Free cabinets: which rooms nobody takes at a time of a day, and one room's day.
//!
//! "Taken" = a lesson that is not cancelled (its own cabinet, else its template's) or an
//! event in that cabinet, overlapping the time asked for. Draft weeks count: their
//! cabinets are already promised.
//!
//! Access: any logged-in, active user.
//!
//! Dependencies: `domain` (cabinet and schedule week repositories).
//! Guarantees: all methods return `Result`, no panics.

use std::sync::Arc;

use chrono::{Datelike, Duration, NaiveDate, NaiveTime};
use domain::{
    entities::{
        cabinet::{Cabinet, CabinetOccupation},
        user::User,
    },
    errors::DomainError,
    repositories::{cabinet_repository::CabinetRepository, schedule_week_repository::ScheduleWeekRepository},
};

/// A free cabinet and how long it stays free that day.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct FreeCabinet {
    pub cabinet: Cabinet,
    /// Start of the next occupation after the time asked for; `None` = free to the end of the day.
    pub free_until: Option<NaiveTime>,
}

/// One cabinet's day: what takes it, in time order.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct CabinetDay {
    pub cabinet: Cabinet,
    pub occupations: Vec<CabinetOccupation>,
}

pub struct CabinetService {
    cabinets: Arc<dyn CabinetRepository>,
    weeks: Arc<dyn ScheduleWeekRepository>,
}

impl CabinetService {
    pub fn new(cabinets: Arc<dyn CabinetRepository>, weeks: Arc<dyn ScheduleWeekRepository>) -> Self {
        Self { cabinets, weeks }
    }

    /// Cabinets nobody takes during `[from, to)` on `date`, by number, optionally on one floor.
    ///
    /// # Fail-safe поведение
    /// `InvalidLessonTemplateTime` if `to` is not after `from`; `ScheduleWeekNotFound` if
    /// the week of `date` is not made yet (then every room would look free, which is a lie);
    /// `UserIsInactive` for a deactivated account.
    pub async fn free_cabinets(
        &self,
        user: &User,
        date: NaiveDate,
        from: NaiveTime,
        to: NaiveTime,
        floor: Option<i32>,
    ) -> Result<Vec<FreeCabinet>, DomainError> {
        require_active(user)?;
        if to <= from {
            return Err(DomainError::InvalidLessonTemplateTime);
        }
        self.require_week(date).await?;

        let occupations = self.cabinets.occupations_on(date).await?;
        let cabinets = match floor {
            Some(floor) => self.cabinets.get_by_floor(floor).await?,
            None => self.cabinets.get_all().await?,
        };
        let mut free: Vec<FreeCabinet> = cabinets
            .into_iter()
            .filter_map(|cabinet| {
                let own: Vec<&CabinetOccupation> =
                    occupations.iter().filter(|o| o.cabinet_id == cabinet.id).collect();
                if own.iter().any(|o| o.overlaps(from, to)) {
                    return None;
                }
                let free_until = own.iter().map(|o| o.start).filter(|start| *start >= to).min();
                Some(FreeCabinet { cabinet, free_until })
            })
            .collect();
        free.sort_by_key(|item| item.cabinet.number);
        Ok(free)
    }

    /// What takes cabinet `number` on `date`, in time order (empty if nothing).
    ///
    /// # Fail-safe поведение
    /// `CabinetNotFound` for an unknown number; `ScheduleWeekNotFound` as in `free_cabinets`.
    pub async fn cabinet_day(&self, user: &User, number: i32, date: NaiveDate) -> Result<CabinetDay, DomainError> {
        require_active(user)?;
        let cabinet = self.cabinets.get_by_number(number).await?;
        self.require_week(date).await?;
        let mut occupations: Vec<CabinetOccupation> = self
            .cabinets
            .occupations_on(date)
            .await?
            .into_iter()
            .filter(|o| o.cabinet_id == cabinet.id)
            .collect();
        occupations.sort_by_key(|o| (o.start, o.end));
        Ok(CabinetDay { cabinet, occupations })
    }

    /// The week of `date` must exist (draft or published).
    async fn require_week(&self, date: NaiveDate) -> Result<(), DomainError> {
        let monday = date - Duration::days(i64::from(date.weekday().num_days_from_monday()));
        self.weeks.get_by_id(monday).await.map(|_| ())
    }
}

fn require_active(user: &User) -> Result<(), DomainError> {
    if user.is_active {
        Ok(())
    } else {
        Err(DomainError::UserIsInactive)
    }
}
