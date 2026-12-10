import threading
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import numpy as np
import pytest
from filelock import FileLock

from personal_agent import __version__, setup_bot, telegram_desktop
from personal_agent.desktop_wake import ClapGate, is_farewell, is_wake_phrase


def test_windows_background_process_does_not_show_startup_cursor(monkeypatch):
    from personal_agent import windows_identity

    startup = SimpleNamespace(dwFlags=0x01)
    monkeypatch.setattr(windows_identity, 'os', SimpleNamespace(name='nt'))
    monkeypatch.setattr(windows_identity, 'subprocess',
                        SimpleNamespace(STARTUPINFO=lambda: startup, CREATE_NO_WINDOW=0x08000000))
    assert windows_identity.background_process_options() == {'startupinfo': startup, 'creationflags': 0x08000000}
    assert startup.dwFlags == 0x81


def test_desktop_starts_only_a_saved_telegram_account(tmp_path, monkeypatch):
    from personal_agent import voice_common
    from personal_agent.desktop_app import DesktopApi

    app = object.__new__(DesktopApi)
    app._home = tmp_path
    app._schedule_runtime = Mock()
    state = tmp_path/'data'
    state.mkdir()
    config = {'owner_id': 3, 'agent_id': 7}
    monkeypatch.setattr(voice_common, 'CONFIG', config)
    app.start_linked_telegram()
    app._schedule_runtime.assert_not_called()
    (state/'telegram.session').touch()
    (state/'telegram.json').touch()
    app.start_linked_telegram()
    app._schedule_runtime.assert_called_once_with('local', True, automatic=True)
    config['desktop_start_telegram'] = False
    app.start_linked_telegram()
    assert app._schedule_runtime.call_count == 1


def test_automatic_telegram_start_retries_saved_session_without_stopping_vps(tmp_path):
    from personal_agent.desktop_app import DesktopApi

    app = object.__new__(DesktopApi)
    app._home = tmp_path
    (tmp_path/'data').mkdir()
    app._server_enabled = True
    app._operation_lock = threading.Lock()
    app._phase = Mock()
    app._run = Mock()
    app._wait = Mock()
    app._stop = Mock()
    app._refresh = Mock()
    local = {'running': False, 'setup_issue': {'code': 'telegram_session', 'recorded': True}}
    remote = {'running': True}

    def rpc(target, action, *_args, **_kwargs):
        if action == 'runtime':
            return local if target == 'local' else remote

    app._rpc = Mock(side_effect=rpc)
    app._operation_lock.acquire()
    app._activate('local', True, automatic=True)
    app._run.assert_not_called()
    remote['running'] = False
    app._operation_lock.acquire()
    app._activate('local', True, automatic=True)
    app._run.assert_called_once()
    assert app._run.call_args.args[0][-1] == 'start'
    app._stop.assert_not_called()


@pytest.mark.parametrize(('running_version', 'active', 'restarted'), [
    (None, False, True), ('0.12.26', False, True), (__version__, False, False), ('0.12.25', True, False),
])
def test_desktop_restarts_only_an_idle_old_telegram_service(tmp_path, running_version, active, restarted):
    from personal_agent.desktop_app import DesktopApi

    app = object.__new__(DesktopApi)
    app._home = tmp_path
    (tmp_path / 'data').mkdir()
    app._server_enabled = True
    app._operation_lock = threading.Lock()
    app._phase = Mock()
    app._run = Mock()
    app._wait = Mock()
    app._stop = Mock()
    app._refresh = Mock()
    app._rpc = Mock(side_effect=lambda host, action, *args, **kwargs: {
        'ready': host == 'local', 'running': host == 'local', 'app_version': running_version,
        'call': 'connected' if active else 'idle',
    })
    app._operation_lock.acquire()
    app._activate('local', True, automatic=True)
    if restarted:
        app._stop.assert_called_once_with('local')
        assert app._run.call_args.args[0][-1] == 'start'
    else:
        app._stop.assert_not_called()
        app._run.assert_not_called()


def test_clap_and_spoken_phrases():
    gate = ClapGate()
    assert not gate.heard(np.zeros(960, dtype='int16'))
    assert not gate.heard((9000 * np.sin(np.arange(960) * .14)).astype('int16'))
    impulse = np.zeros(960, dtype='int16')
    impulse[80:92] = 14000
    assert gate.heard(impulse)
    assert is_wake_phrase('Salom, Agent nol bir!')
    assert is_wake_phrase('Salom Agent 01.')
    assert not is_wake_phrase('U aytdi, salom Agent 01.')
    assert is_farewell('Suhbatni to‘xtat, iltimos.')
    assert is_farewell('Iltimos, suhbatni to‘xtat.')
    assert not is_farewell('Musiqani to‘xtat.')


async def test_private_bot_owner_controls_desktop(monkeypatch):
    from personal_agent import desktop_rpc
    send = AsyncMock()
    submit = AsyncMock(return_value='Brauzer ochildi.')
    monkeypatch.setattr(setup_bot, 'call', send)
    monkeypatch.setattr(setup_bot, 'owner_chat', lambda _: 7)
    monkeypatch.setattr(desktop_rpc, 'scheduler_snapshot', dict)
    monkeypatch.setattr(telegram_desktop, 'submit', submit)
    msg = {'text': '/kompyuter@fixture sayt a01.uz', 'chat': {'type': 'private', 'id': 7},
           'from': {'id': 7}, 'date': 100, 'message_id': 11}
    await setup_bot.handle_message(None, 'fixture', {'username': 'fixture'}, msg, AsyncMock())
    submit.assert_awaited_once_with('sayt a01.uz', sent_at=100)
    assert send.await_args.kwargs['text'] == 'Brauzer ochildi.'
    await setup_bot.handle_message(None, 'fixture', {'username': 'fixture'}, {
        **msg, 'chat': {'type': 'private', 'id': 8}, 'from': {'id': 8}}, AsyncMock())
    submit.assert_awaited_once()


async def test_desktop_rejects_stale_commands_and_dispatches_in_open_window(tmp_path, monkeypatch):
    monkeypatch.setattr(telegram_desktop, 'STATE', tmp_path)
    monkeypatch.setattr(telegram_desktop, 'APP_HOME', tmp_path)
    monkeypatch.setattr(telegram_desktop, 'desktop_unlocked', lambda: True)
    monkeypatch.setitem(telegram_desktop.CONFIG, 'desktop_permissions',
                        dict.fromkeys(telegram_desktop.CAPABILITIES, True))
    monkeypatch.setattr(telegram_desktop.controls, 'require_desktop_permission', Mock())
    player = Mock()
    monkeypatch.setattr(telegram_desktop.controls, 'play_youtube', player)
    stop = threading.Event()
    live = SimpleNamespace(phase='idle', lock=threading.Lock(), desktop_busy=False)
    worker = threading.Thread(target=telegram_desktop.serve, args=(stop, live), daemon=True)
    assert 'muddati' in await telegram_desktop.submit('youtube musiqa', sent_at=time.time() - 91)
    assert 'ilovasini oching' in await telegram_desktop.submit('youtube musiqa', sent_at=time.time())
    with FileLock(str(tmp_path / 'desktop.lock')):
        worker.start()
        try:
            request = telegram_desktop.command("YouTube dan musiqa qo'y.")
            assert 'brauzerga yuborildi' in await telegram_desktop.submit(request, sent_at=time.time())
            player.assert_called_once_with('musiqa')
            monkeypatch.setitem(telegram_desktop.CONFIG, 'desktop_permissions', {})
            assert 'ruxsatlarini yoqing' in await telegram_desktop.submit(request, sent_at=time.time())
            player.assert_called_once()
        finally:
            stop.set()
            worker.join(timeout=2)
