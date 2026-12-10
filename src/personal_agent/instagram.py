"""Owned Instagram accounts through the official Meta Graph API."""
import ipaddress
import re
import time
from pathlib import Path
from urllib.parse import urlsplit

import aiohttp

from .setup_wizard import private_json, save_secret
from .voice_common import STATE, configured_secret

VERSION = 'v25.0'
HOSTS = {'instagram': 'graph.instagram.com', 'facebook': 'graph.facebook.com', 'unified': 'graph.facebook.com'}
PROFILE = 'id,username,followers_count,follows_count,media_count'
MEDIA = 'id,caption,media_type,media_product_type,timestamp,like_count,comments_count,permalink'
COMMENTS = 'id,text,timestamp,from,hidden,like_count'
CONNECTION = STATE / 'instagram-account.json'


class InstagramError(ValueError):
    def __init__(self, message, *, uncertain=False, account_lookup_unavailable=False):
        super().__init__(message)
        self.uncertain = uncertain
        self.account_lookup_unavailable = account_lookup_unavailable


def identifier(value):
    if isinstance(value, bool) or not re.fullmatch(r'[0-9]{1,32}', str(value)):
        raise ValueError('Instagram identifikatorini tekshiring.')
    return str(value)


def caption(value, maximum=2200, required=False):
    if not isinstance(value, str) or len(value.strip()) > maximum or required and not value.strip():
        raise ValueError(f'Matn {maximum} belgidan oshmasin va zarur bo‘lsa matn kiriting.')
    return value.strip()


def media_url(value):
    if not isinstance(value, str) or len(value) > 4000 or any(c.isspace() or c == '\\' for c in value):
        raise ValueError('Media uchun ochiq HTTPS havola kiriting.')
    try:
        url = urlsplit(value)
        host = (url.hostname or '').rstrip('.').casefold()
        if (url.scheme != 'https' or '.' not in host or host.endswith(('.localhost', '.local', '.internal'))
                or url.username is not None or url.password is not None or url.port not in (None, 443)
                or url.fragment or '%' in host):
            raise ValueError
        try:
            ip = ipaddress.ip_address(host)
        except ValueError:
            ip = None
        if ip is not None and not ip.is_global:
            raise ValueError
    except ValueError:
        raise ValueError('Media uchun ochiq HTTPS havola kiriting.') from None
    return value


def connection():
    import json
    try:
        return json.loads(CONNECTION.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}


class Instagram:
    def __init__(self, token=None, login=None, account=None):
        record = connection() if login is None else {}
        self.login = login or record.get('login', 'instagram')
        if self.login not in HOSTS:
            raise ValueError('Meta ulanish usulini tanlang.')
        self.account = identifier(account) if account is not None else record.get('account', '')
        self.token = token or configured_secret('INSTAGRAM_ACCESS_TOKEN')
        if not self.token:
            raise InstagramError('Sozlamalar → Ulanishlar → Instagram bo‘limida professional hisob tokenini saqlang.')

    async def broker(self, endpoint, payload):
        if self.login != 'unified':
            raise InstagramError('Bu amal uchun A01’da Instagram orqali kirish tugmasi bilan hisobni ulang.')
        from .instagram_login import service_origin
        return await self.exchange('POST', service_origin() + '/instagram/' + endpoint, payload=payload,
                                   headers={'Authorization': 'Bearer ' + self.token})

    async def request(self, path, *, method='GET', params=None, data=None):
        if self.login == 'unified':
            return await self.broker('graph', {'method': method, 'path': path, 'values': params or data or {}})
        url = f'https://{HOSTS[self.login]}/{VERSION}/{path}'
        return await self.exchange(method, url, params=params, data=data,
                                   headers={'Authorization': 'Bearer ' + self.token})

    @staticmethod
    async def exchange(method, url, *, headers, params=None, data=None, payload=None, timeout=22):
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=timeout)) as http:
                async with http.request(method, url, params=params, data=data, json=payload, headers=headers,
                                        allow_redirects=False) as response:
                    payload = await response.json(content_type=None)
                    if response.status < 300 and isinstance(payload, dict) and not payload.get('error'):
                        return payload
                    error = payload.get('error') if isinstance(payload, dict) else None
                    error = error if isinstance(error, dict) else {}
                    if error.get('reason') == 'instagram_messages_access':
                        raise InstagramError('Instagram DM uchun Meta ruxsat bermadi. Xabarlarga kirishga ruxsat bering va A01’da hisobni qayta ulang.')
                    if error.get('reason') == 'instagram_messages_window':
                        raise InstagramError('Meta bu suhbatga hozir javob yuborishga ruxsat bermadi. Javob berish vaqti o‘tgan bo‘lishi mumkin.')
                    if error.get('reason') == 'schedule_conflict':
                        raise InstagramError('Nashr topilmadi yoki allaqachon bajarilmoqda. Jadval holatini tekshiring.')
                    if error.get('reason') == 'schedule_time':
                        raise InstagramError('Nashr vaqtini hozir va keyingi 30 kun orasida belgilang.')
                    if error.get('code') == 190 or response.status == 401:
                        raise InstagramError('Instagram tokeni yaroqsiz yoki muddati tugagan. Hisobni qayta ulang.')
                    if response.status == 429 or error.get('code') in (4, 17, 32, 613):
                        raise InstagramError('Meta so‘rovlar limitiga yetildi. Keyinroq urinib ko‘ring.')
                    if error.get('code') in (10, 200, 294) or response.status == 403:
                        raise InstagramError('Meta bu amal uchun ruxsat bermadi. Ilova va token ruxsatlarini tekshiring.',
                                             uncertain=response.status >= 500,
                                             account_lookup_unavailable=response.status < 500)
                    raise InstagramError('Meta so‘rovni rad etdi. Media, hisob va ruxsatlarni tekshiring.',
                                         uncertain=response.status >= 500,
                                         account_lookup_unavailable=response.status < 500 and error.get('code') == 100)
        except (aiohttp.ClientError, TimeoutError, ValueError) as exc:
            if isinstance(exc, InstagramError):
                raise
            raise InstagramError('Meta bilan aloqa uzildi. Amal holatini tekshiring.', uncertain=True) from None

    async def identity(self):
        if self.login == 'instagram' and self.account:
            await self.refresh_if_due()
        if self.login == 'unified':
            profile = await self.request(identifier(self.account), params={'fields': PROFILE})
        elif self.login == 'facebook':
            profile = await self.facebook_profile()
        else:
            profile = await self.request('me', params={'fields': PROFILE + ',user_id'})
        if not profile.get('id') and not profile.get('user_id'):
            raise InstagramError('Professional profil topilmadi. Instagram hisobingiz Creator yoki Business turida bo‘lishi kerak.')
        owner = identifier(profile.get('user_id') or profile.get('id'))
        if self.account and owner != self.account:
            raise InstagramError('Instagram hisobi o‘zgargan. Ulanishni qayta tasdiqlang.')
        if not profile.get('username'):
            raise InstagramError('Token bilan professional Instagram profilini topib bo‘lmadi.')
        return {**profile, 'id': owner}

    async def disconnect(self):
        if self.login == 'unified':
            from .instagram_login import service_origin
            await self.exchange('POST', service_origin() + '/instagram/disconnect',
                                headers={'Authorization': 'Bearer ' + self.token})

    async def refresh_if_due(self):
        record = connection()
        remaining = record.get('expires_at', 0) - time.time()
        if record.get('account') == self.account and 0 < remaining < 7 * 86400:
            result = await self.exchange('GET', 'https://graph.instagram.com/refresh_access_token',
                params={'grant_type':'ig_refresh_token', 'access_token':self.token}, headers={})
            token = result.get('access_token')
            if token and result.get('expires_in') and connection() == record:
                save_secret('INSTAGRAM_ACCESS_TOKEN', token)
                private_json(CONNECTION, dict(record, expires_at=time.time() + result['expires_in']))
                self.token = token

    async def facebook_profile(self):
        try:
            result = await self.request('me', params={'fields': f'instagram_business_account{{{PROFILE}}}'})
        except InstagramError as exc:
            if not exc.account_lookup_unavailable:
                raise
        else:
            if profile := result.get('instagram_business_account'):
                return profile

        # System-user tokens can access assigned Instagram accounts even though /me is not a Page.
        account = self.account or await self.facebook_account()
        return await self.request(account, params={'fields': PROFILE})

    async def facebook_account(self):
        choose_id = 'Ulamoqchi bo‘lgan professional Instagram hisob ID’sini kiriting.'
        for path, fields in (('me/assigned_instagram_accounts', 'id'),
                             ('me/accounts', 'instagram_business_account{id}')):
            params = {'fields': fields}
            accounts, cursors = set(), set()
            while True:
                try:
                    result = await self.request(path, params=params)
                except InstagramError as exc:
                    if not exc.account_lookup_unavailable or cursors:
                        raise
                    break
                rows = result.get('data') or []
                if path == 'me/accounts':
                    rows = [row.get('instagram_business_account') or {} for row in rows]
                accounts.update(identifier(row['id']) for row in rows if row.get('id'))
                if len(accounts) > 1:
                    raise InstagramError(f'Bir nechta Instagram hisobi topildi. {choose_id}')
                paging = result.get('paging') or {}
                if not paging.get('next'):
                    if accounts:
                        return accounts.pop()
                    break
                cursor = (paging.get('cursors') or {}).get('after')
                if not cursor or cursor in cursors:
                    raise InstagramError(f'Instagram hisoblari ro‘yxatini tekshirib bo‘lmadi. {choose_id}')
                cursors.add(cursor)
                params = {'fields': fields, 'after': cursor}
        raise InstagramError(f'Professional profil topilmadi. {choose_id}')

    async def posts(self, account, cursor=None, limit=25):
        result = await self.request(f'{identifier(account)}/media', params={
            'fields': MEDIA, 'limit': limit, **({'after': cursor} if cursor else {})})
        return page(result)

    async def comments(self, media, cursor=None, limit=30):
        return page(await self.request(f'{identifier(media)}/comments', params={
            'fields': COMMENTS, 'limit': limit, **({'after': cursor} if cursor else {})}))

    async def replies(self, comment, cursor=None, limit=25):
        return page(await self.request(f'{identifier(comment)}/replies', params={
            'fields': COMMENTS, 'limit': limit, **({'after': cursor} if cursor else {})}))

    async def reply(self, comment, text):
        return await self.request(f'{identifier(comment)}/replies', method='POST',
                                  data={'message': caption(text, 1000, required=True)})

    async def hide(self, comment, hidden):
        return await self.request(identifier(comment), method='POST', data={'hide': 'true' if hidden else 'false'})

    async def delete(self, comment):
        return await self.request(identifier(comment), method='DELETE')

    async def comments_enabled(self, media, enabled):
        return await self.request(identifier(media), method='POST',
                                  data={'comment_enabled': 'true' if enabled else 'false'})

    async def insights(self, node, post=False):
        metrics = 'views,reach,saved,shares,total_interactions' if post else 'reach,views,total_interactions'
        params = {'metric': metrics}
        if not post:
            params.update(period='day', metric_type='total_value')
        return (await self.request(f'{identifier(node)}/insights', params=params)).get('data', [])

    async def container(self, account, parameters):
        result = await self.request(f'{identifier(account)}/media', method='POST', data=parameters)
        return identifier(result.get('id'))

    async def upload(self, container, path):
        if self.login != 'facebook':
            raise ValueError('Mahalliy video yuklash uchun Facebook Page tokeni kerak. Instagram Login bilan ochiq video havoladan foydalaning.')
        path = Path(path)
        size = path.stat().st_size
        if not path.is_file() or not 1 <= size <= 1_000_000_000:
            raise ValueError('Video hajmi 1 GB dan oshmasin.')
        url = f'https://rupload.facebook.com/ig-api-upload/{VERSION}/{identifier(container)}'
        with path.open('rb') as source:
            result = await self.exchange('POST', url, data=source, timeout=240, headers={
                'Authorization': 'OAuth ' + self.token, 'offset': '0', 'file_size': str(size),
                'Content-Type': 'application/octet-stream'})
        if result.get('success') is not True:
            raise InstagramError('Meta video yuklanganini tasdiqlamadi.')

    async def container_status(self, container):
        return (await self.request(identifier(container), params={'fields':'status_code'})).get('status_code')

    async def publish(self, account, container):
        return await self.request(f'{identifier(account)}/media_publish', method='POST',
                                  data={'creation_id': identifier(container)})


def page(result):
    paging = result.get('paging') or {}
    return {'items': result.get('data', []),
            'next': (paging.get('cursors') or {}).get('after') if paging.get('next') else None}


async def profile_snapshot(key=None, login=None, expires_in=None, account=None):
    client = Instagram(key, login, account)
    profile = await client.identity()
    recent = await client.posts(profile['id'], limit=12)
    if key:
        save_secret('INSTAGRAM_ACCESS_TOKEN', key)
        record = {'login': client.login, 'account': profile['id']}
        if expires_in:
            record['expires_at'] = time.time() + expires_in
        private_json(CONNECTION, record)
    return {**profile, 'recent_posts': recent['items'], 'login': client.login}


def command(argv):
    """Owner-facing read and local video operations used by Hermes skills."""
    import argparse
    import asyncio

    parser = argparse.ArgumentParser(prog='a01 instagram')
    modes = parser.add_subparsers(dest='action', required=True)
    modes.add_parser('profile')
    modes.add_parser('insights')
    video = modes.add_parser('video')
    video.add_argument('source', type=Path)
    video.add_argument('--start', default=0)
    video.add_argument('--end')
    video.add_argument('--framing', choices=('crop', 'fit'), default='crop')
    video.add_argument('--mute', action='store_true')
    args = parser.parse_args(argv)

    async def run():
        if args.action == 'video':
            from .instagram_video import render
            target = await render(args.source.resolve(), start=args.start, end=args.end,
                                  framing=args.framing, mute=args.mute)
            return {'path': str(target)}
        if args.action == 'profile':
            return await profile_snapshot()
        client = Instagram()
        profile = await client.identity()
        return {'profile': profile, 'insights': await client.insights(profile['id'])}

    return asyncio.run(run())
