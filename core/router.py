"""
Работа с роутером Huawei через huawei-lte-api 2.x.

Это единственный модуль проекта, который импортирует huawei_lte_api:
все особенности библиотеки (enum-аргументы, закрытие соединения,
перечень эндпоинтов) собраны здесь. UI работает только с RouterSession
и SessionWorker.

Импорт библиотеки ленивый — пакет core импортируется и без неё
(например, в тестах чистой логики).
"""
from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any

from core.band_lock import (
    BandLockPlan,
    NetModeSettings,
    locked_bands,
    modem_supports_5g,
    plan_auto,
    plan_lock,
    plan_restore,
    verify,
)
from core.constants import (
    POLL_EVERY,
    RECONNECT_DELAY_INITIAL,
    RECONNECT_DELAY_MAX,
    RECONNECT_REOPEN_AFTER,
)
from core.errors import (
    ErrorKind,
    MobileDataDisabled,
    NetModeUnavailable,
    classify_error,
    error_code,
    humanize_error,
    is_unsupported_endpoint,
)
from core.i18n import t
from core.models import Snapshot, build_snapshot
from core.parsers import (
    parse_access_modes,
    parse_antenna_response,
    parse_supported_bands,
)

logger = logging.getLogger("Hua4GMon.router")

DEFAULT_USERNAME = "admin"
DEFAULT_TIMEOUT = 4.0
MIN_POLL_INTERVAL = 0.2     # защита роутера от опроса «без пауз»

# (url, username, password, timeout) → (connection, client)
ClientFactory = Callable[[str, str, str, float], tuple[Any, Any]]


def configure_library_logging() -> None:
    """huawei-lte-api 2.x пишет пароль в DEBUG-лог — держим её не ниже INFO."""
    logging.getLogger("huawei_lte_api").setLevel(logging.INFO)


def library_version() -> str:
    try:
        from importlib.metadata import version
        return version("huawei-lte-api")
    except Exception:
        return "unknown"


# Модуль RSA-2048, как у ключей роутеров Huawei. Для проверки, что
# шифрование работает, закрытый ключ не нужен — подходит любой нечётный
# модуль такой длины.
_SELF_TEST_RSA_N = "c" + "f" * 511
_SELF_TEST_RSA_E = "10001"


def library_self_test() -> list[str]:
    """Проверяет, что huawei-lte-api со всеми зависимостями работает в этой сборке.

    Windows-сборка содержит только нужные библиотеке нативные модули
    pycryptodomex (tools/bundle_filter.py). Проверка импортирует клиент,
    разбирает XML-ответ так же, как библиотека, и шифрует блок обоими
    способами, которыми библиотека шифрует данные для роутера.
    Возвращает строки отчёта; при неисправности бросает исключение.
    """
    import importlib

    import xmltodict
    for module in ("huawei_lte_api.Client", "huawei_lte_api.Connection"):
        importlib.import_module(module)
    from huawei_lte_api.Tools import Tools

    parsed = xmltodict.parse("<response><SignalIcon>5</SignalIcon></response>")
    if parsed != {"response": {"SignalIcon": "5"}}:
        raise RuntimeError(f"xmltodict: unexpected result {parsed!r}")
    for padding, name in ((0, "PKCS#1 v1.5"), (1, "OAEP")):
        first, second = (Tools.rsa_encrypt(_SELF_TEST_RSA_E, _SELF_TEST_RSA_N,
                                           b"Hua4GMon", padding) for _ in range(2))
        # Один блок RSA-2048 = 512 hex-символов; случайное дополнение
        # делает два шифротекста разными.
        if len(first) != 512 or first == second:
            raise RuntimeError(f"RSA {name}: unexpected ciphertext")
    return [f"huawei-lte-api {library_version()}", "XML: OK",
            "RSA PKCS#1 v1.5 + OAEP: OK"]


def huawei_client_factory(url: str, username: str, password: str,
                          timeout: float, *, socket_binder: Any = None) -> tuple[Any, Any]:
    import requests
    from huawei_lte_api.Client import Client
    from huawei_lte_api.Connection import Connection

    # Local router traffic must not inherit a desktop HTTP proxy or netrc auth.
    transport = requests.Session()
    transport.trust_env = False
    if socket_binder is not None:
        from core.local_transport import router_adapter
        transport.mount('http://', router_adapter(socket_binder))
    transport.hooks['response'].append(_check_http_status)

    class RouterConnection(Connection):
        def close(self) -> None:
            # The library leaves a supplied requests_session to its owner.
            try:
                super().close()
            finally:
                transport.close()

    try:
        connection = RouterConnection(url, username=username, password=password,
                                      timeout=timeout, requests_session=transport)
    except Exception:
        transport.close()
        raise
    try:
        return connection, Client(connection)
    except Exception:
        _safe_close(connection)
        raise


def _check_http_status(response: Any, **kwargs: Any) -> None:
    # huawei-lte-api checks HTTP status on POST, but not on GET.
    # HTTP 200 Huawei XML errors are still handled by the library as before.
    try:
        response.raise_for_status()
    except Exception:
        # Hooks run before requests consumes the body; release failed responses.
        response.close()
        raise


def _network_mode_arg(mode: str) -> Any:
    """Режим сети для set_net_mode: enum, если он известен библиотеке.

    Коды 5G-режимов в NetworkModeEnum отсутствуют — для них библиотека
    принимает строку.
    """
    from huawei_lte_api.enums.net import NetworkModeEnum
    try:
        return NetworkModeEnum(mode)
    except ValueError:
        return mode


def _safe_close(connection: Any) -> None:
    try:
        connection.close()
    except Exception:
        logger.debug("Connection close failed (ignored)", exc_info=True)


def _reraise_if_link_lost(exc: BaseException) -> None:
    if classify_error(exc) in (ErrorKind.NETWORK, ErrorKind.SESSION):
        raise exc


@dataclass(frozen=True, slots=True)
class RouterConfig:
    """Настройки модема, прочитанные для экрана «Сеть»."""
    net_mode: NetModeSettings | None
    locked: list[int] | None           # [] = AUTO, None = не прочитано
    antenna: int | None


class RouterSession:
    """Сессия с одним роутером. Все запросы сериализуются одним замком."""

    def __init__(self, ip: str, password: str, *,
                 username: str = DEFAULT_USERNAME,
                 timeout: float = DEFAULT_TIMEOUT,
                 factory: ClientFactory | None = None) -> None:
        self.ip = ip
        self.url = f"http://{ip}"
        self.username = username
        self.password = password
        self.timeout = timeout
        self._factory = factory or huawei_client_factory
        self._lock = threading.RLock()
        self._connection: Any = None
        self._client: Any = None
        self.survey_enabled = False
        self.read_lte_rank = False
        self._ri_retry_at = 0.0
        self._next_survey_read = 0.0
        self._survey_unsupported: set[str] = set()
        self._tick = 0
        self._cache: dict[str, dict[str, Any]] = {}
        self._unsupported: set[str] = set()
        self._data_off_pending = False
        self.device_info: dict[str, Any] = {}
        self.supported_bands: list[int] = []
        self.access_modes: list[str] = []
        self.caps_known = False         # net-mode-list прочитан (режимы и бэнды)
        self.original_net_mode: NetModeSettings | None = None

    # ---- жизненный цикл ----

    @property
    def is_open(self) -> bool:
        return self._client is not None

    @property
    def supports_5g(self) -> bool:
        return modem_supports_5g(self.access_modes)

    @property
    def locks_lte_only(self) -> bool:
        """Band Lock переводит модем в «только 4G».

        Только если режимы модема прочитаны и среди них нет 5G: пока
        net-mode-list не прочитан, режим сети не меняется — иначе
        5G-модем, занятый при подключении, потерял бы 5G.
        """
        return self.caps_known and "03" in self.access_modes and not self.supports_5g

    def open(self) -> dict[str, Any]:
        """Вход в роутер (или повторный вход). Старая сессия закрывается."""
        with self._lock:
            self._close_locked()
            connection, client = self._factory(
                self.url, self.username, self.password, self.timeout)
            try:
                info = client.device.information() or {}
            except Exception:
                _safe_close(connection)
                raise
            self._connection, self._client = connection, client
            self.device_info = dict(info)
            self._tick = 0
            self._cache.clear()
            self._unsupported.clear()
            self._ri_retry_at = 0.0
            self._survey_unsupported.clear()
            self._next_survey_read = 0.0
            self.supported_bands = []
            self.access_modes = []
            self.caps_known = False
            try:
                self._read_capabilities_locked()
            except Exception as exc:
                if classify_error(exc) in (ErrorKind.SESSION, ErrorKind.LOGIN_FATAL):
                    raise
                logger.debug('Capabilities unavailable after login', exc_info=True)
            if self._data_off_pending:
                # reattach выключил данные, а старая сессия не успела их включить.
                self._restore_mobile_data_locked()
            return self.device_info

    def close(self) -> None:
        with self._lock:
            self._close_locked()

    def _restore_mobile_data_locked(self) -> None:
        """Не оставляем мобильные данные выключенными после reattach."""
        try:
            self._require().dial_up.set_mobile_dataswitch(1)
        except Exception:
            logger.warning("Mobile data enable request failed", exc_info=True)
        # A lost response can mean success, and an OK can precede the change.
        try:
            state = self._require().dial_up.mobile_dataswitch() or {}
            if str(state.get('dataswitch', '')).strip() == '1':
                self._data_off_pending = False
        except Exception:
            logger.warning("Could not verify mobile data", exc_info=True)

    def _close_locked(self) -> None:
        if self._data_off_pending and self._client is not None:
            self._restore_mobile_data_locked()
        connection = self._connection
        self._connection = None
        self._client = None
        if connection is not None:
            _safe_close(connection)

    def _require(self) -> Any:
        if self._client is None:
            raise ConnectionError("Нет сессии с роутером")
        return self._client

    def _read_capabilities_locked(self) -> None:
        if self.original_net_mode is None:
            self.original_net_mode = self._read_net_mode_locked()
        try:
            nml = self._require().net.net_mode_list()
        except Exception as exc:
            _reraise_if_link_lost(exc)
            logger.debug("net_mode_list unavailable", exc_info=True)
            return
        self.supported_bands = parse_supported_bands(nml)
        self.access_modes = parse_access_modes(nml)
        self.caps_known = bool(self.access_modes) and all(
            mode in {"00", "01", "02", "03"} or "08" in mode for mode in self.access_modes
        )

    # ---- опрос ----

    def _optional_getters(self, client: Any) -> dict[str, Callable[[], Any]]:
        return {
            'plmn': client.net.current_plmn,
            'traffic': client.monitoring.traffic_statistics,
            'month': client.monitoring.month_statistics,
            'dataswitch': client.dial_up.mobile_dataswitch,
        }

    def _read_lte_ri(self) -> Any:
        """Optional HiLink rank indicator. Never reuse a previous cell's RI."""
        endpoint = 'device/ri'
        get = getattr(self._connection, 'get', None)
        if (endpoint in self._unsupported or not callable(get)
                or time.monotonic() < self._ri_retry_at):
            return None
        previous = self._connection.timeout
        try:
            self._connection.timeout = (1.0, 1.0)
            response = get(endpoint)
            if isinstance(response, dict) and 'ri' in response:
                return response['ri']
            self._ri_retry_at = time.monotonic() + 30
        except Exception as exc:
            if is_unsupported_endpoint(exc) or error_code(exc) == 100003:
                self._unsupported.add(endpoint)
            else:
                self._ri_retry_at = time.monotonic() + 30
            logger.debug("Optional LTE RI unavailable", exc_info=True)
        finally:
            self._connection.timeout = previous
        return None

    def fetch(self) -> dict[str, Any]:
        """Свежие сигнал, PLMN и состояние сети; статистика — по POLL_EVERY."""
        with self._lock:
            client = self._require()
            tick = self._tick
            self._tick += 1
            before = self._read_network_status(client)
            signal = dict(client.device.signal() or {})

            for name, getter in self._optional_getters(client).items():
                if name in self._unsupported:
                    continue
                every = POLL_EVERY.get(name, 1)
                due = name in ('plmn', 'dataswitch') or tick % every == 0 or name not in self._cache
                if not due:
                    continue
                try:
                    self._cache[name] = dict(getter() or {})
                except Exception as exc:
                    self._cache.pop(name, None)
                    if is_unsupported_endpoint(exc):
                        self._unsupported.add(name)
                        continue
                    kind = classify_error(exc)
                    if kind in (ErrorKind.NETWORK, ErrorKind.SESSION):
                        raise
                    logger.debug("Optional endpoint %s failed", name, exc_info=True)

            survey_data: dict[str, Any] = {}
            if self.survey_enabled and time.monotonic() >= self._next_survey_read:
                self._next_survey_read = time.monotonic() + 5.0
                if 'net/cell-info' not in self._survey_unsupported:
                    try:
                        survey_data['_survey_cells'] = client.net.cell_info()
                    except Exception as exc:
                        survey_data['_survey_error'] = self._survey_read_error('net/cell-info', exc)
                sources, errors = self._extra_cell_sources()
                survey_data['_extra_cells'] = sources
                survey_data['_extra_cell_errors'] = errors
            ri = self._read_lte_ri() if self.read_lte_rank and (
                signal.get('rsrp') or signal.get('sinr')) else None
            after = self._read_network_status(client)
            self._cache['status'] = after
            fields = ('ServiceStatus', 'ConnectionStatus', 'SimStatus', 'CurrentNetworkTypeEx')
            uncertain = (not before or not after or
                         any(before.get(k) != after.get(k) for k in fields))
            radio_plmn = str(signal.get('plmn') or '').strip()
            network_plmn = str(self._cache.get('plmn', {}).get('Numeric') or '').strip()
            if radio_plmn and network_plmn and radio_plmn != network_plmn:
                uncertain = True
            merged: dict[str, Any] = dict(signal)
            merged['_network_uncertain'] = uncertain
            if uncertain:
                merged['_observed_plmn'] = radio_plmn
            for name in ('plmn', 'status', 'traffic', 'month', 'dataswitch'):
                merged.update(self._cache.get(name, {}))
            merged.update(survey_data)
            merged['_lte_ri'] = ri if not uncertain else None
            return merged

    def _survey_read_error(self, endpoint: str, exc: Exception) -> str:
        if error_code(exc) == 100003:
            self._survey_unsupported.add(endpoint)
            return t('Роутер запретил чтение {endpoint} (100003).').format(endpoint=endpoint)
        if classify_error(exc) is ErrorKind.SESSION:
            raise exc
        if is_unsupported_endpoint(exc):
            self._survey_unsupported.add(endpoint)
        return humanize_error(exc)

    def _extra_cell_sources(self) -> tuple[dict[str, Any], dict[str, str]]:
        """Read-only documented CPE endpoints; unsupported firmware is not retried.

        Hardware validation required: device/nbrcellinfo and device/seccellinfo.
        """
        data: dict[str, Any] = {}
        errors: dict[str, str] = {}
        get = getattr(self._connection, 'get', None)
        if not callable(get):
            return data, errors
        old_timeout = self._connection.timeout
        self._connection.timeout = (1.0, 1.0)
        try:
            for endpoint in ('device/nbrcellinfo', 'device/seccellinfo'):
                if endpoint in self._survey_unsupported:
                    continue
                try:
                    data[endpoint] = get(endpoint)
                except Exception as exc:
                    errors[endpoint] = self._survey_read_error(endpoint, exc)
        finally:
            self._connection.timeout = old_timeout
        return data, errors

    def _read_network_status(self, client: Any) -> dict[str, Any]:
        if 'status' in self._unsupported:
            return {}
        try:
            return dict(client.monitoring.status() or {})
        except Exception as exc:
            if classify_error(exc) is ErrorKind.SESSION:
                raise
            if is_unsupported_endpoint(exc):
                self._unsupported.add('status')
            logger.debug('Network status unavailable', exc_info=True)
            return {}

    def discover_networks(self) -> tuple[dict[str, Any], dict[str, str]]:
        """Explicit search only: some firmware interrupts data during PLMN search."""
        dumps: dict[str, Any] = {}
        errors: dict[str, str] = {}
        with self._lock:
            client = self._require()
            old_timeout = getattr(self._connection, 'timeout', self.timeout)
            self._connection.timeout = (4.0, 60.0)
            try:
                for name in ('plmn_list', 'cell_info'):
                    try:
                        dumps[name] = getattr(client.net, name)()
                    except Exception as exc:
                        errors[name] = humanize_error(exc)
            finally:
                self._connection.timeout = old_timeout
                self._cache.clear()
        return dumps, errors

    # ---- настройки сети ----

    def _read_net_mode_locked(self) -> NetModeSettings | None:
        try:
            return NetModeSettings.from_response(self._require().net.net_mode())
        except Exception as exc:
            _reraise_if_link_lost(exc)
            logger.debug("net_mode unavailable", exc_info=True)
            return None

    def read_net_mode(self) -> NetModeSettings | None:
        with self._lock:
            return self._read_net_mode_locked()

    def _net_mode_for_write(self) -> NetModeSettings:
        """Текущие настройки сети для read-modify-write перед записью.

        При неполном или устаревшем снимке запись отменяется.
        """
        with self._lock:
            current = self._read_net_mode_locked()
            if current is not None and self.original_net_mode is None:
                # Исходные настройки фиксируются до первой записи программы.
                self.original_net_mode = current
        if current is None:
            raise NetModeUnavailable()
        return current

    def plan_band_lock(self, bands: Iterable[int]) -> BandLockPlan:
        """План фиксации. Для 5G-модемов режим сети не меняется."""
        current = self._net_mode_for_write()
        with self._lock:
            if not self.caps_known:
                self._read_capabilities_locked()    # при подключении не прочитались
        return plan_lock(current, bands, force_lte_only=self.locks_lte_only and "08" not in current.network_mode)

    def plan_all_bands(self) -> BandLockPlan:
        return plan_auto(self._net_mode_for_write(), self.original_net_mode)

    def plan_restore_original(self) -> BandLockPlan | None:
        if self.original_net_mode is None:
            return None
        return plan_restore(self.original_net_mode)

    def apply_plan(self, plan: BandLockPlan) -> bool:
        """Записывает план и перечитывает настройки. True — подтверждено."""
        with self._lock:
            client = self._require()
            if plan.expected is not None and self._read_net_mode_locked() != plan.expected:
                raise NetModeUnavailable()
            client.net.set_net_mode(plan.lteband, plan.networkband,
                                    _network_mode_arg(plan.networkmode))
            try:
                read_back = self._read_net_mode_locked()
            except Exception:
                # Запись прошла, а перечитать не удалось — «не подтверждено»,
                # а не «роутер отклонил команду».
                logger.warning("Net mode read-back failed after write", exc_info=True)
                read_back = None
            return verify(plan, read_back, self.supported_bands)

    # ---- антенна, перезагрузка, связь ----

    def read_antenna(self) -> int | None:
        """Текущий режим антенны: первый геттер, который дал код 0..3.

        Hardware validation required: какой геттер отвечает на B636/B535.
        """
        with self._lock:
            device = self._require().device
            for getter in ('get_antenna_settings', 'antenna_type',
                           'antenna_status', 'antenna_set_type'):
                try:
                    res = getattr(device, getter)()
                except Exception as exc:
                    _reraise_if_link_lost(exc)
                    continue
                logger.info("Antenna %s -> %r", getter, res)
                code = parse_antenna_response(res)
                if code is not None:
                    return code
            return None

    def set_antenna(self, code: int) -> None:
        from huawei_lte_api.enums.device import AntennaTypeEnum
        with self._lock:
            self._require().device.set_antenna_settings(AntennaTypeEnum(code))

    def apply_antenna(self, code: int) -> int | None:
        with self._lock:
            self.set_antenna(code)
            try:
                return self.read_antenna()
            except Exception:
                logger.warning("Antenna read-back unavailable after write", exc_info=True)
                return None

    def read_config(self) -> RouterConfig:
        net = self.read_net_mode()
        return RouterConfig(net, locked_bands(net, self.supported_bands),
                            self.read_antenna())

    def reboot(self) -> None:
        from huawei_lte_api.enums.device import ControlModeEnum
        with self._lock:
            self._require().device.set_control(ControlModeEnum.REBOOT)

    def reattach(self, pause: float = 3.0,
                 sleep: Callable[[float], None] = time.sleep) -> bool | None:
        """True — команда подтверждена, None — данные включены, но отключение
        не подтверждено, False — не удалось подтвердить восстановление.
        """
        with self._lock:
            client = self._require()
            data = client.dial_up.mobile_dataswitch() or {}
            switch = str(data.get('dataswitch', '')).strip()
            if switch == '0':
                raise MobileDataDisabled()
            if switch != '1':
                raise ValueError(t('Состояние мобильных данных неизвестно. Переподключение отменено.'))
            self._data_off_pending = True
            try:
                client.dial_up.set_mobile_dataswitch(0)
            except Exception:
                logger.warning("Mobile data disable response lost", exc_info=True)
                confirmed = False
            else:
                confirmed = True
        if confirmed:
            sleep(pause)
        for attempt in range(3):
            with self._lock:
                if self._data_off_pending and self._client is not None:
                    self._restore_mobile_data_locked()
                if not self._data_off_pending:
                    return True if confirmed else None
            if attempt < 2:
                sleep(1.0)
        # Keep the pending flag for close/open if the router is unreachable.
        return False

    # ---- диагностика ----

    def collect_diagnostics(self) -> tuple[dict[str, Any], dict[str, str]]:
        """Сырые ответы GET-эндпоинтов для отчёта об ошибке (только чтение)."""
        dumps: dict[str, Any] = {}
        errors: dict[str, str] = {}
        with self._lock:
            client = self._require()
            calls: dict[str, Callable[[], Any]] = {
                'device_information': client.device.information,
                'device_signal': client.device.signal,
                'device_antenna_settings': client.device.get_antenna_settings,
                'net_current_plmn': client.net.current_plmn,
                'net_net_mode': client.net.net_mode,
                'net_net_mode_list': client.net.net_mode_list,
                'net_cell_info': client.net.cell_info,
                'monitoring_status': client.monitoring.status,
                'monitoring_traffic_statistics': client.monitoring.traffic_statistics,
                'dialup_mobile_dataswitch': client.dial_up.mobile_dataswitch,
            }
            if callable(getattr(self._connection, 'get', None)):
                calls['device_ri'] = lambda: self._connection.get('device/ri')
                calls['device_nbrcellinfo'] = lambda: self._connection.get('device/nbrcellinfo')
                calls['device_seccellinfo'] = lambda: self._connection.get('device/seccellinfo')
            for name, fn in calls.items():
                try:
                    dumps[name] = fn()
                except Exception as exc:
                    errors[name] = f"{type(exc).__name__}: {exc}"
        return dumps, errors


class SessionWorker(threading.Thread):
    """Фоновый поток: вход, опрос, переподключение, выход.

    Колбэки вызываются из этого потока — UI сам переносит их в свой
    главный поток. Закрытие сессии тоже выполняется здесь, поэтому
    stop() никогда не блокирует интерфейс.

    Политика ошибок:
      * сетевая ошибка — повтор на той же сессии; после
        RECONNECT_REOPEN_AFTER ошибок подряд — повторный вход;
      * истёкшая сессия — сразу повторный вход;
      * ошибки входа (пароль, блокировка, «уже вошли») — стоп: повторные
        попытки не помогут и могут заблокировать вход на роутере.
    """

    def __init__(self, session: RouterSession, *,
                 interval: Callable[[], float],
                 on_connected: Callable[[dict[str, Any]], None],
                 on_snapshot: Callable[[Snapshot], None],
                 on_status: Callable[[str, float | None, BaseException | None], None],
                 on_fatal: Callable[[BaseException], None],
                 on_stopped: Callable[[], None] | None = None,
                 auto_reconnect: bool = True,
                 on_metadata: Callable[[dict[str, Any]], None] | None = None) -> None:
        super().__init__(daemon=True, name="hua4gmon-session")
        self.session = session
        self.auto_reconnect = auto_reconnect
        self._interval = interval
        self._on_connected = on_connected
        self._on_metadata = on_metadata
        self._on_snapshot = on_snapshot
        self._on_status = on_status
        self._on_fatal = on_fatal
        self._on_stopped = on_stopped
        self._stop_evt = threading.Event()
        self._running = threading.Event()
        self._running.set()

    def stop(self) -> None:
        self._stop_evt.set()
        self._running.set()

    def pause(self) -> None:
        self._running.clear()

    def resume(self) -> None:
        self._running.set()

    def run(self) -> None:
        try:
            for attempt in range(3):
                try:
                    info = self.session.open()
                    break
                except Exception as exc:
                    if self._stop_evt.is_set():
                        return
                    if (attempt == 2 or not self.auto_reconnect or
                            classify_error(exc) is not ErrorKind.NETWORK or
                            getattr(exc, 'response', None) is not None):
                        self._on_fatal(exc)
                        return
                    delay = min(RECONNECT_DELAY_INITIAL * 2**attempt, RECONNECT_DELAY_MAX)
                    self._on_status('reconnecting', delay, exc)
                    if self._stop_evt.wait(delay):
                        return
            if self._stop_evt.is_set():
                return
            self._on_connected(info)
            self._loop()
        finally:
            self.session.close()
            if self._on_stopped is not None:
                self._on_stopped()

    def _loop(self) -> None:
        failures = 0
        delay = RECONNECT_DELAY_INITIAL
        while not self._stop_evt.is_set():
            if not self._running.is_set():
                self._running.wait()
                continue
            try:
                raw = self.session.fetch()
            except Exception as exc:
                kind = classify_error(exc)
                if kind is ErrorKind.LOGIN_FATAL or not self.auto_reconnect:
                    self._on_fatal(exc)
                    return
                failures += 1
                # Трассировка — для ошибок, не похожих на обрыв связи (баг в разборе).
                logger.warning("Poll failed (%s): %s", kind.value, exc,
                               exc_info=kind is ErrorKind.OTHER)
                self._on_status('reconnecting', delay, exc)
                if self._stop_evt.wait(delay):
                    return
                delay = min(delay * 2, RECONNECT_DELAY_MAX)
                if kind is ErrorKind.SESSION or failures >= RECONNECT_REOPEN_AFTER:
                    try:
                        info = self.session.open()
                    except Exception as exc2:
                        if classify_error(exc2) is ErrorKind.LOGIN_FATAL:
                            self._on_fatal(exc2)
                            return
                        logger.warning("Re-login failed: %s", exc2)
                        continue
                    if self._stop_evt.is_set():
                        return
                    if self._on_metadata is not None:
                        self._on_metadata(info)
                    # «Подключено» — только после успешного опроса (ниже):
                    # вход удался, но данные могут по-прежнему не идти.
                continue
            if failures:
                failures = 0
                delay = RECONNECT_DELAY_INITIAL
                self._on_status('connected', None, None)
            try:
                snap = build_snapshot(raw, self.session.supported_bands)
            except Exception:
                logger.exception("Snapshot build failed — tick skipped")
            else:
                self._on_snapshot(snap)
            if self._stop_evt.wait(max(MIN_POLL_INTERVAL, float(self._interval()))):
                return
