import { apiFetch } from './client';
import { requireAuthenticatedUser } from './access';

export interface CabinetInfoDto {
  number: number;
  floor: number;
  description: string | null;
  capacity: number | null;
}

export interface FreeCabinetDto extends CabinetInfoDto {
  /** `HH:MM` of the next occupation that day; null = free to the end of the day. */
  free_until: string | null;
}

export interface CabinetOccupationDto {
  start: string;
  end: string;
  kind: 'lesson' | 'event';
  /** Lesson: subject; event: its title. */
  title: string;
  /** Lesson: class ("2027б") or group; event: null. */
  target: string | null;
}

export interface CabinetDayDto {
  cabinet: CabinetInfoDto;
  occupations: CabinetOccupationDto[];
}

/** Cabinets nobody takes during `from`–`to` (`HH:MM`) on `date` (`YYYY-MM-DD`). */
export async function fetchFreeCabinets(date: string, from: string, to: string): Promise<FreeCabinetDto[]> {
  requireAuthenticatedUser();
  const query = new URLSearchParams({ date, from, to });
  return apiFetch<FreeCabinetDto[]>(`/api/cabinets/free?${query.toString()}`);
}

/** What takes cabinet `number` on `date`. */
export async function fetchCabinetDay(number: number, date: string): Promise<CabinetDayDto> {
  requireAuthenticatedUser();
  return apiFetch<CabinetDayDto>(`/api/cabinets/${number}/day?date=${encodeURIComponent(date)}`);
}
