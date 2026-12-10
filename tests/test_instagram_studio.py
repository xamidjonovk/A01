from datetime import datetime, timedelta, timezone
import asyncio
from unittest.mock import AsyncMock, MagicMock, Mock, call

import pytest

from personal_agent import instagram, instagram_studio


@pytest.fixture
def studio(monkeypatch, tmp_path):
    monkeypatch.setattr(instagram_studio, 'STATE', tmp_path)
    return instagram_studio.Studio(lambda: None)


async def test_cancel_browser_login_releases_studio(studio, monkeypatch):
    from personal_agent import instagram_login

    started = asyncio.Event()

    async def waiting(*, switch_account=False):
        started.set()
        await asyncio.Future()

    monkeypatch.setattr(instagram_login, 'login', waiting)
    connect = asyncio.create_task(studio.handle('login', {}))
    await started.wait()
    assert await studio.handle('login-cancel', {}) == {'cancelled': True}
    assert await connect == {'cancelled': True}
    assert await studio.handle('login-cancel', {}) == {'cancelled': False}
    assert not studio.write.locked()


async def test_unified_profile_uses_only_a01_session(monkeypatch):
    monkeypatch.setenv('A01_PUBLIC_ORIGIN', 'https://connect.example.org')
    exchange = AsyncMock(return_value={'username': 'example_brand', 'id': '42'})
    monkeypatch.setattr(instagram.Instagram, 'exchange', exchange)
    profile = await instagram.Instagram('opaque-session', 'unified', '42').identity()
    assert profile['username'] == 'example_brand'
    exchange.assert_awaited_once_with('POST', 'https://connect.example.org/instagram/graph',
        payload={'method':'GET', 'path':'42', 'values':{'fields':instagram.PROFILE}},
        headers={'Authorization':'Bearer opaque-session'})


async def test_media_creation_and_publish_are_separate(studio):
    client = AsyncMock()
    client.container.side_effect = ['111', '222', '333']
    client.container_status.return_value = 'FINISHED'
    client.publish.return_value = {'id': '456'}
    client.request.return_value = {'permalink': 'https://www.instagram.com/p/example/'}
    result = await studio.prepare(client, {'id': '123', 'username': 'company'}, {
        'kind': 'carousel', 'url': 'https://media.example/1.jpg\nhttps://media.example/2.jpg', 'caption': 'Caption'})
    assert result['phase'] == 'prepared'
    assert client.container.await_args.args[1] == {'media_type': 'CAROUSEL', 'children': '111,222', 'caption': 'Caption'}
    client.publish.assert_not_awaited()
    with pytest.raises(ValueError):
        await studio.finish(client, '987', {'container': '333', 'publish': True})
    await studio.finish(client, '123', {'container': '333'})
    client.publish.assert_not_awaited()
    result = await studio.finish(client, '123', {'container': '333', 'publish': True})
    client.publish.assert_awaited_once_with('123', '333')
    assert result['post'] == '456'
    assert result['phase'] == 'published'


async def test_uncertain_publish_is_not_repeated(studio):
    studio.state['draft'] = {'owner': '123', 'container': '555', 'phase': 'prepared'}
    client = AsyncMock()
    client.container_status.return_value = 'FINISHED'
    client.publish.side_effect = instagram.InstagramError('Network timeout', uncertain=True)
    with pytest.raises(instagram.InstagramError):
        await studio.finish(client, '123', {'container': '555', 'publish': True})
    with pytest.raises(ValueError, match='holatini'):
        await studio.finish(client, '123', {'container': '555', 'publish': True})
    client.publish.assert_awaited_once()
    client.container_status.return_value = 'PUBLISHED'
    assert (await studio.finish(client, '123', {'container': '555'}))['phase'] == 'published'


async def test_auto_reply_skips_old_own_and_previously_handled_comments(studio):
    now = datetime.now(timezone.utc)
    studio.state['rule'] = {'enabled': True, 'owner': '123', 'media': '555', 'keyword': 'narx',
                            'reply': 'Saytdagi narxlarni ko‘ring.', 'since': (now - timedelta(minutes=2)).timestamp()}
    rows = [
        {'id': '11', 'text': 'Narx qancha?', 'timestamp': now.isoformat(), 'from': {'username': 'visitor'}},
        {'id': '22', 'text': 'Narx qancha?', 'timestamp': now.isoformat(), 'from': {'username': 'owner'}},
        {'id': '33', 'text': 'Narx qancha?', 'timestamp': (now - timedelta(days=2)).isoformat(), 'from': {'username': 'visitor'}},
        {'id': '44', 'text': 'Narxlarni ko‘rdim', 'timestamp': now.isoformat(), 'from': {'username': 'visitor'}},
    ]
    client = AsyncMock()
    client.comments.return_value = {'items': rows, 'next': None}
    client.reply.return_value = {'id': '66'}
    studio.owned = AsyncMock(return_value=(client, {'id': '123', 'username': 'owner'}))
    await studio.scan()
    await studio.scan()
    client.reply.assert_awaited_once_with('11', 'Saytdagi narxlarni ko‘ring.')
    assert studio.state['rule']['sent'] == 1


async def test_one_linked_account_and_owned_media_scope(studio):
    client = AsyncMock()
    client.posts.return_value = {'items': [{'id': '555'}], 'next': None}
    client.comments.return_value = {'items': [{'id': '111'}], 'next': None}
    studio.owned = AsyncMock(return_value=(client, {'id':'123', 'username': 'company'}))
    await studio.handle('profile', {})
    await studio.handle('comments', {'media': '555'})
    with pytest.raises(ValueError):
        await studio.handle('hide', {'media': '555', 'comment': '222', 'hidden': True})
    assert client.hide.await_count == 0
    await studio.handle('hide', {'media': '555', 'comment': '111', 'hidden': True})
    client.hide.assert_awaited_once_with('111', True)


@pytest.fixture
def graph(monkeypatch):
    def mock(*responses):
        session = MagicMock()
        session.__aenter__.return_value = session
        session.request.return_value = request = MagicMock()
        request.__aenter__.side_effect = [Mock(status=status, json=AsyncMock(return_value=payload))
                                         for status, payload in responses]
        monkeypatch.setattr(instagram.aiohttp, 'ClientSession', Mock(return_value=session))
        return session.request

    return mock


async def test_facebook_system_user_token_finds_assigned_account(graph):
    account = '17841400000000001'
    request = graph((400, {'error': {'code': 100}}), (200, {'data': [{'id': account}]}),
                    (200, {'id': account, 'username': 'company'}))
    assert (await instagram.Instagram('token', 'facebook').identity())['id'] == account
    assert [entry.args[1].split('/v25.0/')[-1] for entry in request.call_args_list] == [
        'me', 'me/assigned_instagram_accounts', account]
    assert all(entry.kwargs['headers'] == {'Authorization': 'Bearer token'} for entry in request.call_args_list)


async def test_facebook_page_token_still_uses_linked_profile(graph):
    profile = {'id': '42', 'username': 'company'}
    request = graph((200, {'instagram_business_account': profile}))
    assert await instagram.Instagram('token', 'facebook').identity() == profile
    assert request.call_count == 1


async def test_facebook_discovery_can_fall_back_to_managed_pages(graph):
    request = graph((200, {}), (403, {'error': {'code': 200}}),
                    (200, {'data': [{}, {'instagram_business_account': {'id': '42'}}]}),
                    (200, {'id': '42', 'username': 'company'}))
    assert (await instagram.Instagram('token', 'facebook').identity())['id'] == '42'
    assert request.call_args_list[2].args[1].endswith('/me/accounts')


async def test_facebook_discovery_requires_choice_when_another_account_is_on_next_page(monkeypatch):
    request = AsyncMock(side_effect=[{}, {'data': [{'id': '42'}],
        'paging': {'next': 'https://graph.facebook.com/next', 'cursors': {'after': 'cursor'}}},
        {'data': [{'id': '43'}]}])
    monkeypatch.setattr(instagram.Instagram, 'request', request)
    with pytest.raises(instagram.InstagramError, match='Bir nechta Instagram hisobi.*ID'):
        await instagram.Instagram('token', 'facebook').identity()
    assert request.await_args == call('me/assigned_instagram_accounts', params={'fields': 'id', 'after': 'cursor'})
    assert request.await_count == 3


async def test_facebook_connect_and_refresh_use_explicit_account(studio, monkeypatch, tmp_path, graph):
    path = tmp_path / 'instagram-account.json'
    monkeypatch.setattr(instagram, 'CONNECTION', path)
    save_secret = Mock()
    monkeypatch.setattr(instagram, 'save_secret', save_secret)
    monkeypatch.setattr(instagram, 'configured_secret', lambda name: 'token')
    profile = {'id': '42', 'username': 'company'}
    request = graph((400, {'error': {'code': 100}}), (200, profile), (200, {'data': []}),
                    (400, {'error': {'code': 100}}), (200, profile))
    result = await studio.handle('connect', {'key': 'token', 'login': 'facebook', 'account': ' 42 '})
    assert result == {**profile, 'recent_posts': [], 'login': 'facebook'}
    assert instagram.connection() == {'login': 'facebook', 'account': '42'}
    assert await instagram.Instagram().identity() == profile
    save_secret.assert_called_once_with('INSTAGRAM_ACCESS_TOKEN', 'token')
    assert request.call_count == 5


async def test_facebook_new_token_does_not_reuse_stored_account(studio, monkeypatch, tmp_path, graph):
    path = tmp_path / 'instagram-account.json'
    monkeypatch.setattr(instagram, 'CONNECTION', path)
    instagram.private_json(path, {'login': 'facebook', 'account': '42'})
    save_secret = Mock()
    monkeypatch.setattr(instagram, 'save_secret', save_secret)
    request = graph((200, {}), (200, {'data': []}), (200, {'data': []}))
    with pytest.raises(instagram.InstagramError, match='Professional profil.*ID'):
        await studio.handle('connect', {'key': 'new-token', 'login': 'facebook'})
    assert instagram.connection()['account'] == '42'
    assert request.call_args.args[1].endswith('/me/accounts')
    save_secret.assert_not_called()


@pytest.mark.parametrize(('status', 'code', 'message'), [(401, 190, 'yaroqsiz'), (429, 4, 'limitiga'),
                                                       (503, 100, 'Meta so‘rovni rad etdi')])
async def test_facebook_discovery_preserves_token_rate_and_server_errors(graph, status, code, message):
    request = graph((400, {'error': {'code': 100}}), (status, {'error': {'code': code}}))
    with pytest.raises(instagram.InstagramError, match=message):
        await instagram.Instagram('token', 'facebook').identity()
    assert request.call_count == 2


@pytest.mark.parametrize('url', ['file:///tmp/post.jpg', 'https://localhost/a.jpg', 'https://127.0.0.1/a.jpg',
    'https://user@media.example/a.jpg', 'https://media.example:444/a.jpg', 'https://media.example/a\\b.jpg'])
def test_media_only_accepts_public_https(url):
    with pytest.raises(ValueError):
        instagram.media_url(url)
    assert instagram.media_url('https://media.example/image.jpg') == 'https://media.example/image.jpg'
