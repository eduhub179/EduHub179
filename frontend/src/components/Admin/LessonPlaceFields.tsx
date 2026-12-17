import React, {useEffect, useMemo, useRef, useState} from 'react';
import type {CabinetDto, SlotDto} from '../../api';

export interface Place {
    date: string;
    start: string;
    end: string;
    cabinetId: string;
}

interface CabinetPickerProps {
    cabinetId: string;
    cabinets: CabinetDto[];
    onChange: (cabinetId: string) => void;
}

export const CabinetPicker: React.FC<CabinetPickerProps> = ({cabinetId, cabinets, onChange}) => {
    const [open, setOpen] = useState(false);
    const pickerRef = useRef<HTMLDivElement>(null);
    const {floors, other} = useMemo(() => {
        const byFloor = new Map<string, CabinetDto[]>();
        const otherCabinets: CabinetDto[] = [];
        for (const cabinet of cabinets) {
            const number = String(cabinet.number);
            if (!/^\d{3}$/.test(number)) {
                otherCabinets.push(cabinet);
                continue;
            }
            const floor = number[0];
            byFloor.set(floor, [...(byFloor.get(floor) ?? []), cabinet]);
        }
        return {
            floors: [...byFloor.entries()].sort(([a], [b]) => a.localeCompare(b)),
            other: otherCabinets,
        };
    }, [cabinets]);

    useEffect(() => {
        if (!open) return;
        const closeOnOutsidePointer = (event: PointerEvent) => {
            if (event.target instanceof Node && !pickerRef.current?.contains(event.target)) {
                setOpen(false);
            }
        };
        document.addEventListener('pointerdown', closeOnOutsidePointer);
        return () => document.removeEventListener('pointerdown', closeOnOutsidePointer);
    }, [open]);

    const selectedCabinet = cabinets.find((cabinet) => cabinet.id === cabinetId);
    const selectedLabel = selectedCabinet
        ? `${selectedCabinet.number}${selectedCabinet.description ? ` — ${selectedCabinet.description}` : ''}`
        : 'также как обычно';
    const selectCabinet = (id: string) => {
        onChange(id);
        setOpen(false);
    };

    return (
        <div className="admin__cabinet-select" ref={pickerRef}>
            <button
                type="button"
                className="admin__secondary admin__cabinet-select-trigger"
                aria-haspopup="true"
                aria-expanded={open}
                onClick={() => setOpen((current) => !current)}
            >
                {selectedLabel} <span aria-hidden="true">{open ? '▴' : '▾'}</span>
            </button>
            {open && (
                <div className="admin__cabinet-menu">
                    <table className="admin__table admin__cabinet-picker">
                        <tbody>
                            <tr>
                                <th>Обычно</th>
                                <td>
                                    <button
                                        type="button"
                                        className={!cabinetId ? '' : 'admin__secondary'}
                                        aria-pressed={!cabinetId}
                                        onClick={() => selectCabinet('')}
                                    >
                                        также как обычно
                                    </button>
                                </td>
                            </tr>
                            {floors.map(([floor, floorCabinets]) => (
                                <tr key={floor}>
                                    <th>{floor} этаж</th>
                                    <td>
                                        <div className="admin__cabinet-options">
                                            {floorCabinets.map((cabinet) => (
                                                <button
                                                    key={cabinet.id}
                                                    type="button"
                                                    className={cabinetId === cabinet.id ? '' : 'admin__secondary'}
                                                    aria-pressed={cabinetId === cabinet.id}
                                                    onClick={() => selectCabinet(cabinet.id)}
                                                >
                                                    {cabinet.number}
                                                </button>
                                            ))}
                                        </div>
                                    </td>
                                </tr>
                            ))}
                        </tbody>
                    </table>
                    {other.length > 0 && (
                        <div className="admin__cabinet-other">
                            <span className="admin__muted">Другие кабинеты</span>
                            <div className="admin__cabinet-options">
                                {other.map((cabinet) => (
                                    <button
                                        key={cabinet.id}
                                        type="button"
                                        className={cabinetId === cabinet.id ? '' : 'admin__secondary'}
                                        aria-pressed={cabinetId === cabinet.id}
                                        onClick={() => selectCabinet(cabinet.id)}
                                    >
                                        {cabinet.number}{cabinet.description ? ` — ${cabinet.description}` : ''}
                                    </button>
                                ))}
                            </div>
                        </div>
                    )}
                </div>
            )}
        </div>
    );
};

interface PlaceFieldsProps {
    place: Place;
    cabinets: CabinetDto[];
    onChange: (place: Place) => void;
    showTimeFields?: boolean;
}

/** Place fields shared by the one-off lesson and lesson move forms. */
export const PlaceFields: React.FC<PlaceFieldsProps> = ({place, cabinets, onChange, showTimeFields = true}) => (
    <div className="admin__place-fields">
        <label>
            Дата{' '}
            <input type="date" required value={place.date} onChange={(event) => onChange({...place, date: event.target.value})} />
        </label>
        {showTimeFields && (
            <>
                <label>
                    С{' '}
                    <input type="time" required value={place.start} onChange={(event) => onChange({...place, start: event.target.value})} />
                </label>
                <label>
                    до{' '}
                    <input type="time" required value={place.end} onChange={(event) => onChange({...place, end: event.target.value})} />
                </label>
            </>
        )}
        <div className="admin__wide">
            <span>Кабинет</span>
            <CabinetPicker
                cabinetId={place.cabinetId}
                cabinets={cabinets}
                onChange={(cabinetId) => onChange({...place, cabinetId})}
            />
        </div>
    </div>
);

export const placeInput = (place: Place) => ({
    date: place.date,
    start_time: place.start,
    end_time: place.end,
    cabinet_id: place.cabinetId || null,
});

export const intervalsFromSlots = (slots: SlotDto[]) => {
    const seen = new Set<string>();
    return slots
        .map(({start_time, end_time}) => ({start: start_time.slice(0, 5), end: end_time.slice(0, 5)}))
        .filter(({start, end}) => {
            const key = `${start}-${end}`;
            if (seen.has(key)) return false;
            seen.add(key);
            return true;
        })
        .sort((a, b) => a.start.localeCompare(b.start));
};

export const timeInMinutes = (time: string) => {
    const [hours, minutes] = time.split(':').map(Number);
    return hours * 60 + minutes;
};
