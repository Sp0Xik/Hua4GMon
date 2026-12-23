"""
Состояние сессии мониторинга — общее для Windows и Android.

SignalState получает снимки (Snapshot) и считает всё, что нужно для
наведения антенны: пики и «Δ до пика», историю для графиков, джиттер, события смены соты,
таблицу лучших сот, лог сессии для CSV, признак устаревших данных.

Класс не потокобезопасен намеренно: его вызывает только главный поток UI.
"""
from __future__ import annotations

import datetime
import math
from collections import deque
from dataclasses import dataclass

from core.constants import (
    BEST_CELLS_SHOWN,
    CELL_EVENTS_MAX,
    DEFAULT_GRAPH_PARAM,
    GRAPH_HISTORY,
    JITTER_WINDOW,
    SESSION_LOG_MAX,
    STALE_FACTOR,
    STALE_MIN_SECONDS,
)
from core.models import METRICS, NR_METRICS, CellKey, Snapshot

TRACKED: tuple[str, ...] = METRICS + NR_METRICS

@dataclass(frozen=True, slots=True)
class CellChange:
    """Смена обслуживающей соты."""
    at: str                 # время ЧЧ:ММ:СС
    old: CellKey
    new: CellKey
    old_label: str
    new_label: str


@dataclass(slots=True)
class CellStats:
    """Лучшие значения, увиденные на одной соте одного оператора за сессию.

    Сота — обслуживающая (первичная) несущая: DL EARFCN + PCI. SINR и
    RSRP — её значения (роутер отдаёт метрики только первичной несущей),
    агрегация видна в подписи бэнда. Оператор (PLMN) — часть ключа: при
    совместном использовании сети одна и та же сота у двух операторов —
    две строки, их можно сравнить после смены SIM-карты.
    """
    key: CellKey
    band_label: str
    enodeb: int | None
    sector: int | None
    plmn: str = ''
    operator: str = ''
    best_sinr: float | None = None
    best_rsrp: float | None = None
    samples: int = 0
    cell_id: int | None = None

    def update(self, snap: Snapshot) -> None:
        self.samples += 1
        if self.key.identity is not None:
            self.cell_id = self.key.identity
        sinr = snap.nr_sinr if self.key.nr else snap.sinr
        if sinr is not None and (self.best_sinr is None or sinr > self.best_sinr):
            self.best_sinr = sinr
        rsrp = snap.nr_rsrp if self.key.nr else snap.rsrp
        if rsrp is not None and (self.best_rsrp is None or rsrp > self.best_rsrp):
            self.best_rsrp = rsrp
        if snap.enodeb is not None:
            self.enodeb, self.sector = snap.enodeb, snap.sector
        if snap.operator:
            self.operator = snap.operator
        if self.key.nr and snap.nr_band:
            self.band_label = snap.nr_band
        elif snap.band_label and snap.band_label != '-':
            self.band_label = snap.band_label

    @property
    def operator_label(self) -> str:
        """'МегаФон (25002)', '25002' или '-', если роутер PLMN не отдал."""
        if self.operator and self.plmn:
            return f"{self.operator} ({self.plmn})"
        return self.operator or self.plmn or "-"

    def is_current(self, snap: Snapshot | None) -> bool:
        """Модем сейчас на этой соте этого оператора."""
        return snap is not None and snap.registered and snap.cell == self.key and snap.plmn == self.plmn


def cell_label(snap: Snapshot) -> str:
    """'B3 · PCI 287' — короткая подпись соты."""
    band = f"B{snap.bands[0]}" if snap.bands else "?"
    pci = snap.pci if snap.pci is not None else "?"
    key = snap.cell
    identity = f" · {'NCI' if key.nr else 'ECI'} {key.identity}" if key.identity is not None else ""
    return f"{snap.nr_band if key.nr else band} · PCI {key.pci if key.nr else pci}{identity} {snap.plmn}".strip()


class SignalState:
    """Накопленное состояние сессии мониторинга."""

    def __init__(self, history: int = GRAPH_HISTORY,
                 log_max: int = SESSION_LOG_MAX,
                 graph_param: str = DEFAULT_GRAPH_PARAM) -> None:
        self._history_len = history
        self._log_max = log_max
        self.graph_param = graph_param
        self._clear()

    def _clear(self) -> None:
        """Пустое состояние сессии (размеры буферов и метрика графика — прежние)."""
        self.history: dict[str, deque[float]] = {
            p: deque(maxlen=self._history_len) for p in TRACKED}
        self.history_times: dict[str, deque[float]] = {
            p: deque(maxlen=self._history_len) for p in TRACKED}
        self.peaks: dict[str, float | None] = dict.fromkeys(TRACKED)
        self.session_min: dict[str, float | None] = dict.fromkeys(TRACKED)
        self.session_max: dict[str, float | None] = dict.fromkeys(TRACKED)
        self.log: deque[dict] = deque(maxlen=self._log_max)
        self.events: deque[CellChange] = deque(maxlen=CELL_EVENTS_MAX)
        self.cells: dict[tuple[str, CellKey], CellStats] = {}   # (PLMN, сота)
        self.observed_bands: set[int] = set()
        self.last: Snapshot | None = None
        self.last_ok: float | None = None
        self._cell: CellKey | None = None
        self._cell_plmn = ''
        self._cell_label = ''
        self._rsrp_in_cell = 0          # отсчётов RSRP с последней смены соты

    # ---- управление ----

    def reset_peaks(self) -> None:
        self.peaks = dict.fromkeys(TRACKED)

    def reset(self) -> None:
        """Полный сброс (новое подключение). Выбранная метрика графика сохраняется."""
        self._clear()

    # ---- приём данных ----

    def ingest(self, snap: Snapshot, now: float,
               wall: datetime.datetime | None = None, *,
               preserve_cell: bool = False) -> CellChange | None:
        """Принимает снимок. Возвращает событие смены соты, если оно было."""
        wall = wall or datetime.datetime.now()
        self.last = snap
        self.last_ok = now

        if not snap.registered:
            # A gap is not a zero or a line joining two different networks.
            for p in TRACKED:
                self.history[p].append(float('nan'))
                self.history_times[p].append(now)
            if not preserve_cell:
                self._cell = None
            self._rsrp_in_cell = 0
            self._append_log(snap.display(), wall)
            return None

        for p in TRACKED:
            v = snap.metric(p)
            # Keep missing LTE/NR samples as gaps on the shared time axis.
            if v is None:
                self.history[p].append(float('nan'))
                self.history_times[p].append(now)
                continue
            self.history[p].append(v)
            self.history_times[p].append(now)
            peak, lo, hi = self.peaks[p], self.session_min[p], self.session_max[p]
            if peak is None or v > peak:
                self.peaks[p] = v
            if lo is None or v < lo:
                self.session_min[p] = v
            if hi is None or v > hi:
                self.session_max[p] = v

        change = self._track_cell(snap, wall)
        if change is not None:
            self._rsrp_in_cell = 0
        if snap.metric('rsrp') is not None:
            self._rsrp_in_cell += 1

        self.observed_bands.update(snap.bands)
        self._append_log(snap, wall)
        return change

    def _track_cell(self, snap: Snapshot, wall: datetime.datetime) -> CellChange | None:
        key = snap.cell
        if not key.known:
            return None
        previous = self._cell
        same_radio = (previous is not None and self._cell_plmn == snap.plmn
                      and (key.earfcn, key.pci, key.nr) == (previous.earfcn, previous.pci, previous.nr))
        if previous is not None and same_radio:
            if key.identity is None:
                key = previous
            elif previous.identity is None:
                old = self.cells.pop((snap.plmn, previous))
                target = self.cells.get((snap.plmn, key))
                if target is None:
                    old.key = key
                    self.cells[(snap.plmn, key)] = old
                else:
                    target.samples += old.samples
                    for metric in ('best_rsrp', 'best_sinr'):
                        value = getattr(old, metric)
                        current = getattr(target, metric)
                        if value is not None and (current is None or value > current):
                            setattr(target, metric, value)
                self._cell = key
        stats = self.cells.get((snap.plmn, key))
        if stats is None:
            stats = CellStats(key, snap.band_label, snap.enodeb, snap.sector,
                              snap.plmn, snap.operator)
            self.cells[(snap.plmn, key)] = stats
        stats.update(snap)

        label = cell_label(snap)
        change = None
        if self._cell is not None and (key != self._cell or snap.plmn != self._cell_plmn):
            change = CellChange(wall.strftime('%H:%M:%S'), self._cell, key,
                                self._cell_label, label)
            self.events.append(change)
        self._cell = key
        self._cell_plmn = snap.plmn
        self._cell_label = label
        return change

    def is_current_cell(self, stats: CellStats) -> bool:
        return bool(self.last and self.last.registered and self.last.cell.known
                    and stats.key == self._cell and stats.plmn == self._cell_plmn)

    def _append_log(self, snap: Snapshot, wall: datetime.datetime) -> None:
        self.log.append({
            'ts': wall.isoformat(timespec='seconds'),
            'registration': snap.registration, 'connection': snap.connection,
            'rsrp': snap.rsrp, 'rssi': snap.rssi,
            'sinr': snap.sinr, 'rsrq': snap.rsrq,
            'nr_rsrp': snap.nr_rsrp, 'nr_sinr': snap.nr_sinr, 'nr_rsrq': snap.nr_rsrq,
            'nci': snap.nci, 'nr_pci': snap.nr_pci, 'nr_arfcn': snap.nr_arfcn,
            'plmn': snap.plmn,
            'cell_id': snap.cell_id,
            'enodeb': snap.enodeb, 'sector': snap.sector,
            'pci': snap.pci, 'earfcn': snap.earfcn,
            'bands': snap.bands_compact, 'rat': snap.rat,
            'lte_carriers': ' + '.join(f'{c.bandwidth:g}MHz@{c.earfcn}(B{c.band})'
                                       for c in snap.lte_carriers),
        })

    # ---- вычисляемые величины ----

    def current(self, param: str) -> float | None:
        return self.last.metric(param) if self.last is not None and self.last.registered else None

    def delta_to_peak(self, param: str) -> float | None:
        """Сколько дБ не хватает до лучшего значения сессии (≤ 0)."""
        cur, peak = self.current(param), self.peaks.get(param)
        if cur is None or peak is None:
            return None
        return round(cur - peak, 1)

    def jitter(self) -> float | None:
        """Размах RSRP за последние JITTER_WINDOW тиков на текущей соте.

        Скачок уровня при смене соты — не «гуляние» антенны.
        """
        hist = self.history['rsrp']
        if min(len(hist), self._rsrp_in_cell) < JITTER_WINDOW:
            return None
        recent = list(hist)[-JITTER_WINDOW:]
        if not all(math.isfinite(v) for v in recent):
            return None
        return max(recent) - min(recent)

    def age(self, now: float) -> float | None:
        return None if self.last_ok is None else now - self.last_ok

    def is_stale(self, now: float, interval: float) -> bool:
        """Данные устарели: ответа нет дольше STALE_FACTOR интервалов."""
        if self.last_ok is None:
            return True
        return now - self.last_ok > max(STALE_MIN_SECONDS, STALE_FACTOR * interval)

    def top_cells(self, n: int = BEST_CELLS_SHOWN) -> list[CellStats]:
        """Лучшие соты сессии: по SINR, затем по RSRP."""
        def key(c: CellStats) -> tuple[float, float]:
            return (c.best_sinr if c.best_sinr is not None else -999.0,
                    c.best_rsrp if c.best_rsrp is not None else -999.0)
        return sorted(self.cells.values(), key=key, reverse=True)[:n]
