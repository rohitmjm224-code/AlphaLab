
from market_data.providers.base import ConnectionMonitor


def test_initial_connection_metrics():
    clock_value = [100.0]
    monitor = ConnectionMonitor(clock=lambda: clock_value[0])

    metrics = monitor.metrics

    assert metrics.connection_attempts == 0
    assert metrics.successful_connections == 0
    assert metrics.reconnects == 0
    assert metrics.disconnects == 0
    assert metrics.is_connected is False
    assert metrics.total_downtime_seconds == 0.0
    assert metrics.current_downtime_seconds == 0.0


def test_successful_initial_connection():
    monitor = ConnectionMonitor()

    monitor.record_attempt()
    monitor.record_connected()

    metrics = monitor.metrics

    assert metrics.connection_attempts == 1
    assert metrics.successful_connections == 1
    assert metrics.reconnects == 0
    assert metrics.is_connected is True


def test_disconnect_and_reconnect_tracking():
    clock_value = [100.0]
    monitor = ConnectionMonitor(clock=lambda: clock_value[0])

    monitor.record_attempt()
    monitor.record_connected()

    clock_value[0] = 110.0
    monitor.record_disconnected("Connection lost")

    metrics = monitor.metrics

    assert metrics.is_connected is False
    assert metrics.disconnects == 1
    assert metrics.current_downtime_seconds == 0.0
    assert metrics.last_disconnect_reason == "Connection lost"

    clock_value[0] = 115.0
    metrics = monitor.metrics

    assert metrics.current_downtime_seconds == 5.0

    monitor.record_attempt()
    monitor.record_connected()

    metrics = monitor.metrics

    assert metrics.successful_connections == 2
    assert metrics.reconnects == 1
    assert metrics.disconnects == 1
    assert metrics.is_connected is True
    assert metrics.total_downtime_seconds == 5.0
    assert metrics.current_downtime_seconds == 0.0


def test_failed_initial_connection_counts_as_downtime_not_disconnect():
    clock_value = [200.0]
    monitor = ConnectionMonitor(clock=lambda: clock_value[0])

    monitor.record_attempt()
    monitor.record_connection_failure("Connection refused")

    clock_value[0] = 205.0
    metrics = monitor.metrics

    assert metrics.connection_attempts == 1
    assert metrics.successful_connections == 0
    assert metrics.disconnects == 0
    assert metrics.is_connected is False
    assert metrics.current_downtime_seconds == 5.0
    assert metrics.last_error == "Connection refused"


def test_multiple_failed_attempts_share_one_downtime_period():
    clock_value = [300.0]
    monitor = ConnectionMonitor(clock=lambda: clock_value[0])

    monitor.record_attempt()
    monitor.record_connection_failure("First failure")

    clock_value[0] = 303.0
    monitor.record_attempt()
    monitor.record_connection_failure("Second failure")

    clock_value[0] = 307.0

    metrics = monitor.metrics

    assert metrics.connection_attempts == 2
    assert metrics.current_downtime_seconds == 7.0
    assert metrics.disconnects == 0
    assert metrics.last_error == "Second failure"


def test_successful_connection_ends_initial_downtime():
    clock_value = [400.0]
    monitor = ConnectionMonitor(clock=lambda: clock_value[0])

    monitor.record_attempt()
    monitor.record_connection_failure("Temporary failure")

    clock_value[0] = 406.0
    monitor.record_attempt()
    monitor.record_connected()

    metrics = monitor.metrics

    assert metrics.successful_connections == 1
    assert metrics.reconnects == 0
    assert metrics.total_downtime_seconds == 6.0
    assert metrics.current_downtime_seconds == 0.0
    assert metrics.is_connected is True


def test_deliberate_stop_does_not_count_as_disconnect():
    monitor = ConnectionMonitor()

    monitor.record_attempt()
    monitor.record_connected()
    monitor.record_stopped()

    metrics = monitor.metrics

    assert metrics.is_connected is False
    assert metrics.disconnects == 0
    assert metrics.reconnects == 0
    assert metrics.current_downtime_seconds == 0.0


def test_duplicate_connected_notification_is_ignored():
    monitor = ConnectionMonitor()

    monitor.record_attempt()
    monitor.record_connected()
    monitor.record_connected()

    metrics = monitor.metrics

    assert metrics.successful_connections == 1
    assert metrics.reconnects == 0
    assert metrics.is_connected is True


def test_disconnect_without_active_connection_does_not_increment_disconnects():
    monitor = ConnectionMonitor()

    monitor.record_disconnected("Connection unavailable")

    metrics = monitor.metrics

    assert metrics.disconnects == 0
    assert metrics.is_connected is False
    assert metrics.last_error == "Connection unavailable"
