"""Local draft approval, comment monitoring and file selection for Instagram."""
import asyncio
import json
import os
import re
import sqlite3
import subprocess
import sys
import time
from contextlib import closing
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

from .instagram import Instagram, InstagramError, caption, identifier, media_url, profile_snapshot
from .instagram_video import VIDEO_EXTENSIONS, render
from .setup_wizard import private_json
from .voice_common import STATE


def matches_keyword(text, keyword):
    phrase = lambda value: ' '.join(re.findall(r'\w+', value.casefold()))
    return ' ' + phrase(keyword) + ' ' in ' ' + phrase(text) + ' '


class Studio:
    def __init__(self, window):
        self.window = window
        self.path = STATE / 'instagram-studio.json'
        try:
            self.state = json.loads(self.path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            self.state = {}
        self.files = {}
        self.write = asyncio.Lock()
        self.worker = None
        self.login_task = None
        self.profile = None
        self.comments_seen = {}
        self.posts_seen = set()

    def save(self):
        private_json(self.path, self.state)

    async def begin(self):
        if self.worker is None and self.state.get('rule', {}).get('enabled'):
            self.worker = asyncio.create_task(self.monitor())

    async def close(self):
        if self.login_task:
            self.login_task.cancel()
            await asyncio.gather(self.login_task, return_exceptions=True)
        if self.worker:
            self.worker.cancel()
            await asyncio.gather(self.worker, return_exceptions=True)

    async def owned(self):
        client = Instagram()
        identity = await client.identity()
        if self.profile != identity['id']:
            self.posts_seen.clear()
            self.comments_seen.clear()
            self.profile = identity['id']
        return client, identity

    async def choose(self):
        import webview
        paths = await asyncio.to_thread(self.window().create_file_dialog, webview.FileDialog.OPEN,
            allow_multiple=False, file_types=('Video (*.mp4;*.mov;*.mkv;*.webm;*.avi;*.m4v)', 'All files (*.*)'))
        if not paths:
            return {}
        path = Path(paths[0]).resolve(strict=True)
        if not path.is_file() or path.suffix.casefold() not in VIDEO_EXTENSIONS:
            raise ValueError('Avval video faylni tanlang.')
        return self.remember(path)

    def remember(self, path):
        file_id = uuid4().hex
        self.files[file_id] = path
        return {'file': file_id, 'name': path.name}

    def file(self, file_id):
        if not isinstance(file_id, str) or file_id not in self.files:
            raise ValueError('Video faylni qayta tanlang.')
        return self.files[file_id]

    async def prepare(self, client, identity, args):
        owner = identity['id']
        existing = self.state.get('draft', {})
        if existing.get('owner') == owner and existing.get('phase') in ('prepared', 'uncertain'):
            raise ValueError('Avval tayyor kontentni yakunlang yoki Meta’dagi holatini tekshiring.')
        kind = args.get('kind')
        text = caption(args.get('caption', ''))
        photo = kind in ('photo', 'story-photo')
        video = kind in ('reel', 'story-video')
        if photo:
            parameters = {'image_url': media_url(args.get('url'))}
            if kind == 'story-photo':
                parameters['media_type'] = 'STORIES'
            else:
                parameters.update(caption=text, alt_text=caption(args.get('alt', ''), 1000))
        elif video:
            parameters = {'media_type': 'REELS' if kind == 'reel' else 'STORIES'}
            if kind == 'reel':
                parameters['caption'] = text
            if args.get('file'):
                if client.login != 'facebook':
                    raise ValueError('Mahalliy video yuklash uchun Facebook Page tokeni kerak. Ochiq HTTPS video havolasi bilan ham e’lon qilishingiz mumkin.')
                path = self.file(args['file'])
                parameters['upload_type'] = 'resumable'
            else:
                parameters['video_url'] = media_url(args.get('url'))
        elif kind == 'carousel':
            raw = str(args.get('url', '')).splitlines()
            members = []
            for line in (line.strip() for line in raw if line.strip()):
                is_video = line.lower().startswith('video ')
                item = 'video_url' if is_video else 'image_url'
                parameters = {item: media_url(line[6:].strip() if is_video else line), 'is_carousel_item': 'true'}
                if is_video:
                    parameters['media_type'] = 'VIDEO'
                members.append(parameters)
            if not 2 <= len(members) <= 10:
                raise ValueError('Karusel uchun 2–10 ta media havola kiriting.')
            children = [await client.container(owner, item) for item in members]
            videos = [child for child, item in zip(children, members) if 'video_url' in item]
            for _ in range(12):
                if not videos:
                    break
                states = [(child, await client.container_status(child)) for child in videos]
                if any(state in ('ERROR', 'EXPIRED') for _, state in states):
                    raise ValueError('Meta karuseldagi videoni tayyorlay olmadi.')
                videos = [child for child, state in states if state != 'FINISHED']
                if videos:
                    await asyncio.sleep(4)
            if videos:
                raise ValueError('Meta karuseldagi videoni hali qayta ishlayapti.')
            parameters = {'media_type': 'CAROUSEL', 'children': ','.join(children), 'caption': text}
        else:
            raise ValueError('Post, Reel, Story yoki karusel turini tanlang.')
        container = await client.container(owner, parameters)
        if video and args.get('file'):
            await client.upload(container, path)
            label = path.name
        elif kind == 'carousel':
            label = f'{len(members)} ta media'
        else:
            address = urlsplit(parameters.get('image_url') or parameters['video_url'])
            label = (address.netloc + address.path)[:220]
        draft = {'owner': owner, 'username': identity['username'], 'container': container, 'kind': kind,
                 'caption': text if not kind.startswith('story-') else '',
                 'label': label, 'phase': 'prepared'}
        self.state['draft'] = draft
        self.save()
        return draft

    async def finish(self, client, owner, args):
        draft = self.state.get('draft', {})
        if draft.get('owner') != owner or draft.get('container') != args.get('container'):
            raise ValueError('Shu akkaunt uchun tayyorlangan kontentni tanlang.')
        phase = await client.container_status(draft['container'])
        if phase in ('PUBLISHED', 'ERROR', 'EXPIRED'):
            draft['phase'] = phase.casefold()
            self.save()
            return draft
        if args.get('publish') is not True:
            return {**draft, 'meta_status': phase}
        if draft['phase'] != 'prepared':
            raise ValueError('Avvalgi e’lon holatini Meta’dan tekshiring.')
        if phase != 'FINISHED':
            raise ValueError('Meta mediani hali tayyorlayapti. Birozdan keyin holatni tekshiring.')
        draft['phase'] = 'uncertain'
        self.save()
        try:
            result = await client.publish(owner, draft['container'])
        except InstagramError as exc:
            if not exc.uncertain:
                draft['phase'] = 'prepared'
                self.save()
            raise
        if not result.get('id'):
            raise ValueError('Meta post raqamini qaytarmadi. Holatni tekshiring.')
        draft.update(phase='published', post=identifier(result['id']))
        self.save()
        try:
            result = await client.request(draft['post'], params={'fields': 'permalink'})
            draft['permalink'] = result.get('permalink')
            self.save()
        except InstagramError:
            pass
        return draft

    def reply_db(self):
        db = sqlite3.connect(STATE / 'instagram-replies.sqlite3')
        db.execute('CREATE TABLE IF NOT EXISTS replies (account TEXT, comment TEXT, status TEXT, stamp REAL, '
                   'PRIMARY KEY (account, comment))')
        return db

    async def reply_once(self, client, owner, comment, reply):
        with closing(self.reply_db()) as db, db:
            claimed = db.execute('INSERT OR IGNORE INTO replies VALUES (?, ?, ?, ?)',
                                 (owner, comment, 'pending', time.time())).rowcount
        if not claimed:
            return {'status': 'already_recorded'}
        try:
            result = await client.reply(comment, reply)
        except InstagramError as exc:
            if not exc.uncertain:
                with closing(self.reply_db()) as db, db:
                    db.execute('DELETE FROM replies WHERE account=? AND comment=?', (owner, comment))
            raise
        with closing(self.reply_db()) as db, db:
            db.execute('UPDATE replies SET status=? WHERE account=? AND comment=?',
                       ('sent' if result.get('id') else 'pending', owner, comment))
        return {'status': 'sent' if result.get('id') else 'pending', 'id': result.get('id')}

    async def scan(self):
        rule = self.state.get('rule', {})
        if not rule.get('enabled'):
            return
        client, profile = await self.owned()
        if rule.get('owner') != profile['id']:
            raise InstagramError('Avtojavob boshqa akkauntga biriktirilgan.')
        cursor = None
        sent = 0
        for _ in range(3):
            batch = await client.comments(rule['media'], cursor)
            for row in batch['items']:
                author = row.get('from') or {}
                username = author.get('username')
                if row.get('hidden') or not username or username.casefold() == profile['username'].casefold():
                    continue
                try:
                    stamp = datetime.fromisoformat(row['timestamp']).timestamp()
                except (KeyError, TypeError, ValueError):
                    continue
                if stamp < max(rule['since'], time.time() - 86400) or not matches_keyword(row.get('text') or '', rule['keyword']):
                    continue
                result = await self.reply_once(client, profile['id'], identifier(row['id']), rule['reply'])
                if result['status'] == 'sent':
                    sent += 1
                if sent == 5:
                    break
            cursor = batch['next']
            if not cursor or sent == 5:
                break
        rule.update(last_check=time.time(), sent=rule.get('sent', 0) + sent, error='')
        self.save()

    async def plan(self, args):
        from .hermes_tasks import run_task

        brief = caption(args.get('brief'), 2200, True)
        mode = args.get('mode')
        formats = {
            'calendar': '7 kunlik taqvim tuz: har kuni mavzu, format, kirish gapi, CTA va o‘lchanadigan ko‘rsatkich.',
            'reel': 'Reel ssenariysi tuz: kirish variantlari, kadrlar, kadr yozuvi, montaj ritmi, subtitr va caption.',
            'caption': 'Post uchun 3 xil kirish, tabiiy caption, bitta aniq chaqiriq va birinchi satr ko‘rinishini yoz.',
            'carousel': 'Karusel qoralamasi: muqova, slaydma-slayd matn, har biriga tasvir g‘oyasi va yakuniy savol.',
            'story': 'Story ketma-ketligi: har kadr matni, so‘rovnoma yoki savol stikeri, yakuniy chaqiriq.',
            'replies': 'Berilgan izohlarni savol, mijoz so‘rovi, shikoyat va spamga ajrat. Har biriga egasi tasdiqlashi uchun javob yoki moderatsiya taklif qil.',
            'repurpose': 'Berilgan materialni Reel, karusel va Storyga mosla. Har format uchun mustaqil kirish va matn yoz.',
            'audit': 'Profil auditi tuz: bio, tavsif, kontent, hamjamiyat; ta’sir va xarajat bo‘yicha sinovlarni tartibla.',
        }
        if mode not in formats:
            raise ValueError('SMM vositasini tanlang.')
        context = ''
        if args.get('profile') is True:
            client, identity = await self.owned()
            stats = {name: identity[name] for name in ('username', 'followers_count', 'media_count') if name in identity}
            posts = (await client.posts(identity['id'], limit=12))['items']
            measurements = [{key: row.get(key) for key in ('media_type', 'timestamp', 'like_count', 'comments_count')}
                            for row in posts]
            context = '\nHaqiqiy profil va oxirgi postlar statistikasi: ' + json.dumps(
                {'profile': stats, 'posts': measurements}, ensure_ascii=False)
        result = await run_task(
            'O‘zbek tilida Instagram marketing hujjatini javob matni sifatida tayyorla. '
            'Post chiqarmagin, izoh yozmagin va akkaunt holatini o‘zgartirmagin. '
            'Raqam yetishmasa taxminni aniq ajrat. Reklama va tijoriy da’volarni uydirma. '
            + formats[mode] + '\nEgasi bergan kontekst: ' + brief + context,
            session_key='instagram-smm', learn=False, auto_deliver=False)
        if not result.get('ok') or not result.get('text'):
            raise ValueError('SMM javobi olinmadi. A01’dagi AI hisobini tekshiring.')
        return {'text': result['text']}

    async def monitor(self):
        while True:
            await asyncio.sleep(120)
            async with self.write:
                try:
                    await self.scan()
                except InstagramError as exc:
                    rule = self.state.get('rule', {})
                    rule.update(error=str(exc), last_check=time.time())
                    self.save()

    async def handle(self, action, args):
        if action == 'state':
            return {key: self.state.get(key) for key in ('draft', 'rule')}
        if action == 'login-cancel':
            return {'cancelled': bool(self.login_task and self.login_task.cancel())}
        if action == 'choose':
            return await self.choose()
        if action == 'plan':
            return await self.plan(args)
        if action == 'render':
            result = await render(self.file(args.get('file')), start=args.get('start') or 0,
                                  end=args.get('end'), framing=args.get('framing'), mute=args.get('mute') is True)
            return self.remember(result)
        if action == 'open-file':
            target = self.file(args.get('file'))
            if sys.platform == 'win32':
                os.startfile(target)
            else:
                subprocess.Popen(['open' if sys.platform == 'darwin' else 'xdg-open', str(target)])
            return {}
        async with self.write:
            if action in ('connect', 'login'):
                if action == 'login':
                    from .instagram_login import login
                    self.login_task = asyncio.create_task(login(switch_account=args.get('switch_account') is True))
                    try:
                        grant = await self.login_task
                    except asyncio.CancelledError:
                        if asyncio.current_task().cancelling():
                            raise
                        return {'cancelled': True}
                    finally:
                        self.login_task = None
                    if grant.get('login') == 'unified':
                        result = await profile_snapshot(grant['session'], 'unified', account=grant['account'])
                    else:
                        result = await profile_snapshot(grant['access_token'], 'instagram', grant['expires_in'])
                else:
                    key = args.get('key', '').strip()
                    if not key:
                        raise ValueError('Meta tokenini kiriting.')
                    login_method = args.get('login')
                    account = args.get('account') if login_method == 'facebook' else None
                    if isinstance(account, str):
                        account = account.strip() or None
                    result = await profile_snapshot(key, login_method, account=account)
                if self.state.get('draft') and self.state['draft'].get('owner') != result['id']:
                    self.state.pop('draft')
                    self.save()
                if self.state.get('rule', {}).get('owner') != result['id'] and self.state.get('rule'):
                    self.state['rule']['enabled'] = False
                    self.save()
                return result
            if action == 'disconnect':
                from dotenv import unset_key
                from filelock import FileLock
                from .instagram import CONNECTION, connection
                from .voice_common import APP_HOME
                path = APP_HOME/'.env'
                if connection().get('login') == 'unified':
                    await Instagram().disconnect()
                with FileLock(str(path) + '.lock', timeout=10):
                    if path.exists():
                        unset_key(str(path), 'INSTAGRAM_ACCESS_TOKEN')
                    os.environ.pop('INSTAGRAM_ACCESS_TOKEN', None)
                    CONNECTION.unlink(missing_ok=True)
                self.state.pop('rule', None)
                self.state.pop('draft', None)
                self.posts_seen.clear()
                self.comments_seen.clear()
                self.profile = None
                self.save()
                return {}
            if action == 'stop-rule':
                if rule := self.state.get('rule'):
                    rule['enabled'] = False
                    self.save()
                return self.state.get('rule')
            client, identity = await self.owned()
            owner = identity['id']
            if action == 'profile':
                posts = await client.posts(owner, args.get('cursor'))
                self.posts_seen.update(identifier(row['id']) for row in posts['items'])
                return {'profile': identity, 'posts': posts, 'login': client.login}
            if action == 'insights':
                post = args.get('media')
                if post and identifier(post) not in self.posts_seen:
                    raise ValueError('O‘z postingizni tanlang.')
                return await client.insights(post or owner, post=bool(post))
            if action == 'prepare':
                return await self.prepare(client, identity, args)
            if action == 'finish':
                return await self.finish(client, owner, args)
            if action == 'discard':
                if self.state.get('draft', {}).get('phase') == 'uncertain':
                    raise ValueError('E’lon holati noaniq. Avval Meta’dagi holatini tekshiring.')
                self.state.pop('draft', None)
                self.save()
                return {}
            media = identifier(args.get('media'))
            if media not in self.posts_seen:
                raise ValueError('Avval shu akkauntdagi postni tanlang.')
            if action == 'comments':
                page = await client.comments(media, args.get('cursor'))
                self.comments_seen.update((identifier(row['id']), media) for row in page['items'])
                return page
            if action == 'comments-toggle':
                return await client.comments_enabled(media, args.get('enabled') is True)
            if action == 'rule':
                keyword, reply = caption(args.get('keyword'), 65, True), caption(args.get('reply'), 1000, True)
                if not re.search(r'\w', keyword):
                    raise ValueError('Kalit so‘zda harf yoki raqam bo‘lsin.')
                await client.comments(media)
                self.state['rule'] = {'owner': owner, 'media': media, 'keyword': keyword, 'reply': reply,
                                      'since': time.time(), 'sent': 0, 'enabled': True}
                self.save()
                await self.begin()
                return self.state['rule']
            comment = identifier(args.get('comment'))
            if self.comments_seen.get(comment) != media:
                raise ValueError('Izohlar ro‘yxatini qayta oching.')
            if action == 'reply':
                return await self.reply_once(client, owner, comment, caption(args.get('text'), 1000, True))
            if action == 'replies':
                return await client.replies(comment)
            if action == 'hide':
                return await client.hide(comment, args.get('hidden') is True)
            if action == 'delete' and args.get('confirmed') is True:
                result = await client.delete(comment)
                self.comments_seen.pop(comment, None)
                return result
        raise ValueError('Instagram amali topilmadi.')
