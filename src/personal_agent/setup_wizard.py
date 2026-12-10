"""Private Uzbek browser onboarding. No passwords or provider output are logged."""
import asyncio
import contextlib
import json
import os
import re
import time
from pathlib import Path
from urllib.parse import urlparse
from filelock import FileLock, Timeout
from telethon import TelegramClient
from telethon.errors import FloodWaitError, PhoneCodeExpiredError, SessionPasswordNeededError
from .voice_common import (APP_HOME, STATE, CONFIG, TelegramSetupError, credentials, find_hermes,
                           hermes_environment, save_config, telegram_api_credentials)

PROVIDERS = {'openai-codex', 'anthropic'}
# Hermes installs the Claude SDK lazily on the first reply; install it during login instead.
HERMES_PROVIDER_EXTRAS = {'anthropic': 'anthropic'}
HERMES_EXTRA_ATTEMPTS = 3
HERMES_EXTRA_TIMEOUT = 30*60
AUTH_HOSTS = {'auth.openai.com', 'claude.ai', 'console.anthropic.com', 'platform.claude.com'}


class HermesConfigurationError(ValueError):
    pass


def auth_error(output, had_url):
    output = output.lower()
    if any(term in output for term in ('http 429', 'status 429', 'rate-limiting')):
        return 'Kirish so‘rovlari cheklangan. Biroz kutib, qayta urinib ko‘ring.'
    if any(term in output for term in ('timed out', 'expired', 'authorization_pending')):
        return 'Kirish vaqti tugadi. Qayta kirib, brauzerda tasdiqlang.'
    if had_url:
        return 'Kirish tasdiqlanmadi. Brauzerdagi xabarni tekshiring va qayta kiring.'
    return 'Kirish sahifasi tayyorlanmadi. Internetni tekshirib, qayta urinib ko‘ring.'

def private_json(path, value):
    from .wiki_store import atomic
    atomic(path, json.dumps(value, ensure_ascii=False, indent=2))
    if os.name != 'nt': path.chmod(0o600)

def save_secret(name, value):
    from dotenv import set_key
    maximum = 4096 if name == 'INSTAGRAM_ACCESS_TOKEN' else 500
    if not isinstance(value, str) or not 10 <= len(value.strip()) <= maximum or any(c in value for c in '\r\n\x00'):
        raise ValueError('Kalit qiymatini tekshiring')
    path = APP_HOME / '.env'
    with FileLock(str(path)+'.lock', timeout=10):
        set_key(str(path), name, value.strip())
        if os.name != 'nt': path.chmod(0o600)
    os.environ[name] = value.strip()

async def stop_process(process):
    if process.returncode is None:
        import psutil
        with contextlib.suppress(psutil.NoSuchProcess):
            for child in psutil.Process(process.pid).children(recursive=True):
                with contextlib.suppress(psutil.NoSuchProcess,psutil.AccessDenied):child.kill()
        with contextlib.suppress(ProcessLookupError):process.kill()
        await process.wait()

class SetupWizard:
    def __init__(self, client_factory=TelegramClient):
        self.client_factory = client_factory
        self.client = None
        self.telegram_lock = None
        self.phone = self.phone_hash = None
        self.pending_credentials=None
        self.telegram_phase='idle'
        self.expires = 0
        self.auth_process = self.auth_task = None
        self.auth = {'phase':'idle', 'urls':[], 'code':'', 'provider':''}
        self.lock = asyncio.Lock()

    def status(self):
        from .services import telegram_startup_issue
        telegram_issue = telegram_startup_issue(STATE)
        try:
            saved = credentials(STATE)
        except TelegramSetupError:
            saved = {}
        return {'hermes_installed':find_hermes().is_file(), 'auth':dict(self.auth),
                'telegram_phase': self.telegram_phase,
                'telegram_connected':bool(not self.client and CONFIG.get('owner_id') and CONFIG.get('agent_id') and not telegram_issue),
                'telegram_repair_available':bool(CONFIG.get('owner_id') and CONFIG.get('agent_id') and (STATE/'telegram.session').is_file()),
                'telegram_issue':telegram_issue,
                'telegram_credentials_saved':bool(saved),
                'telegram_phone_saved':bool(saved.get('phone')),
                'voice_mode':CONFIG.get('setup_voice_mode', 'browser'),
                'gemini_key_present':bool(os.environ.get('GEMINI_API_KEY')),
                'completed':bool(CONFIG.get('setup_completed')), 'provider':CONFIG.get('hermes_provider','openai-codex'),
                'ai_connected':bool(CONFIG.get('ai_connected')),'ai_verified':bool(CONFIG.get('ai_verified'))}

    async def ensure_stopped(self):
        from .desktop_rpc import runtime
        if (await asyncio.to_thread(runtime)).get('running'):
            raise ValueError('Sozlashdan oldin ishlayotgan Telegram xizmatini to‘xtating')

    async def configure(self, key, value):
        try:
            proc = await asyncio.create_subprocess_exec(str(find_hermes()), 'config', 'set', key, value,
                stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL, env=hermes_environment(),
                creationflags=0x08000000 if os.name == 'nt' else 0)
            try:
                if await asyncio.wait_for(proc.wait(), 45) == 0:
                    return
            finally:
                await stop_process(proc)
        except (OSError, TimeoutError):
            pass
        raise HermesConfigurationError('Hermes profiliga sozlamalar yozilmadi. Qayta urinib ko‘ring.')

    async def install_provider_runtime(self, provider: str) -> None:
        """Install the provider's Hermes extra; a sync can fail on a transient Windows file lock."""
        extra = HERMES_PROVIDER_EXTRAS.get(provider)
        if not extra:
            return
        for _ in range(HERMES_EXTRA_ATTEMPTS):
            try:
                proc = await asyncio.create_subprocess_exec(str(find_hermes()), 'pm', 'install', '--extra', extra,
                    stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.DEVNULL,
                    stderr=asyncio.subprocess.DEVNULL, env=hermes_environment(),
                    creationflags=0x08000000 if os.name == 'nt' else 0)
                try:
                    if await asyncio.wait_for(proc.wait(), HERMES_EXTRA_TIMEOUT) == 0:
                        return
                finally:
                    await stop_process(proc)
            except (OSError, TimeoutError):
                pass
        raise HermesConfigurationError('Claude uchun Hermes kutubxonasi o‘rnatilmadi. '
                                       'Internetni tekshirib, «Claude hisobiga kirish»ni qayta bosing.')

    async def start_auth(self, provider, model, consent=False, *, open_browser=None, on_config_error=None):
        async with self.lock:
            await self.ensure_stopped()
            if provider not in PROVIDERS or not isinstance(model,str) or not re.fullmatch(r'[a-zA-Z0-9_.:/-]{1,120}', model):
                raise ValueError('Provayder yoki model noto‘g‘ri')
            if provider == 'anthropic' and consent is not True:
                raise ValueError('Claude Max va qo‘shimcha kreditlar shartini tasdiqlang')
            if self.auth_task and not self.auth_task.done(): raise ValueError('Avval joriy loginni tugating yoki bekor qiling')
            hermes=find_hermes()
            if not hermes.is_file(): raise ValueError('Hermes topilmadi. AI moduli tayyorlanishini kuting yoki qayta urinib ko‘ring.')
            self.auth={'phase':'waiting','urls':[],'code':'','provider':provider}
            self.auth_task = asyncio.create_task(self._read_auth(hermes, provider, model, open_browser, on_config_error))
            return self.status()

    def parse_auth_output(self, text):
        text=re.sub(r'\x1b\[[0-9;]*m','',text)
        urls=[]
        for url in re.findall(r'https://[^\s<>"\x1b]+(?=[\s<>"\x1b])',text):
            url=url.rstrip(').,')
            with contextlib.suppress(ValueError):
                if urlparse(url).netloc in AUTH_HOSTS and len(url)<4000 and url not in urls:
                    urls.append(url)
        self.auth['urls']=urls[-3:]
        codes=re.findall(r'\b[A-Z0-9]{4}-[A-Z0-9]{4,5}\b',text)
        if codes:self.auth['code']=codes[-1]

    async def _read_auth(self, hermes, provider, model, open_browser, on_config_error):
        process = None
        output = ''

        async def consume():
            nonlocal output
            visited = False
            while chunk:=await process.stdout.read(1024):
                output=(output+chunk.decode('utf-8',errors='replace'))[-16000:]
                self.parse_auth_output(output)
                if open_browser and not visited and self.auth['urls']:
                    visited = True
                    try:
                        await asyncio.wait_for(open_browser(self.auth['urls'][-1]), 10)
                    except Exception:
                        self.auth['message'] = 'Brauzer ochilmadi. Quyidagi tugma orqali sahifani oching.'
            await process.wait()

        try:
            # Do not borrow or refresh a login used by another application.
            await self.configure('auth.adopt_external_logins', 'false')
            args = [str(hermes), 'auth', 'add', provider, '--type', 'oauth', '--no-browser']
            if open_browser and provider == 'openai-codex':
                args.extend(('--browser', '--priority', '0'))
            process = self.auth_process = await asyncio.create_subprocess_exec(*args,
                stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
                env=dict(hermes_environment(), PYTHONUNBUFFERED='1'), creationflags=0x08000000 if os.name=='nt' else 0)
            await asyncio.wait_for(consume(),15*60)
            if process.returncode:
                self.auth.update(phase='error', message=auth_error(output, bool(self.auth['urls'])))
                return
            self.auth.update(urls=[], code='', message='Hisob tasdiqlandi. Model sozlanmoqda…')
            await self.install_provider_runtime(provider)
            # A successful CLI OAuth flow stored its own credential. Verify routing config too.
            for key,value in [('model.provider',provider),('model.default',model),('fallback_providers','[]')]:
                await self.configure(key,value)
            selected = 'anthropic-subscription' if provider == 'anthropic' else provider
            models = dict(CONFIG.get('desktop_ai_models', {}), **{selected: model})
            save_config({'hermes_provider':provider,'hermes_model':model,'ai_connected':True,'ai_verified':False,
                         'anthropic_api_enabled':False, 'desktop_ai_models':models})
            from .hermes_tasks import reset_session
            await asyncio.to_thread(reset_session)
            self.auth.update(phase='connected', message='')
        except asyncio.CancelledError: raise
        except HermesConfigurationError as error:
            self.auth.update(phase='error', message=str(error), failure='hermes-config')
            if on_config_error:
                on_config_error(error)
        except TimeoutError:
            self.auth.update(phase='error', message=auth_error('timed out', bool(self.auth['urls'])))
        except Exception:
            self.auth.update(phase='error', message=auth_error('', bool(self.auth['urls'])))
        finally:
            if process is not None:
                await stop_process(process)
            self.auth_process = None
            self.auth.update(code='', urls=[])

    async def auth_input(self, value):
        if self.auth.get('provider')!='anthropic' or not self.auth_process or self.auth_process.returncode is not None:
            raise ValueError('Faol Claude login so‘rovi yo‘q')
        if not isinstance(value,str) or not 1<=len(value)<=4000 or any(c in value for c in '\r\n\x00'): raise ValueError('Tasdiqlash kodini tekshiring')
        try:
            self.auth_process.stdin.write((value.strip()+'\n').encode())
            await self.auth_process.stdin.drain()
        except (OSError, RuntimeError):
            raise ValueError('Claude login muddati tugadi. Qayta kiring.') from None
        return {'ok':True}

    async def cancel_auth(self):
        if self.auth_task and not self.auth_task.done():
            self.auth_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):await self.auth_task
        self.auth={'phase':'idle','urls':[],'code':'','provider':''}
        return {'ok':True}

    async def change_model(self, model, *, verified=False):
        async with self.lock:
            if not verified:
                await self.ensure_stopped()
            if not CONFIG.get('ai_connected') or self.auth.get('phase')=='waiting':raise ValueError('Avval hisobga kirishni tugating')
            if not isinstance(model,str) or not re.fullmatch(r'[a-zA-Z0-9_.:/-]{1,120}',model):raise ValueError('Model nomini tekshiring')
            await self.configure('model.default',model)
            provider = CONFIG['hermes_provider']
            if provider == 'anthropic' and not CONFIG.get('anthropic_api_enabled'):
                provider = 'anthropic-subscription'
            models = dict(CONFIG.get('desktop_ai_models', {}), **{provider: model})
            save_config({'hermes_model':model, 'ai_verified':verified, 'desktop_ai_models':models})
            return {'ok':True}

    async def disconnect_telegram(self):
        if self.client:
            with contextlib.suppress(Exception):await self.client.disconnect()
        self.client=None;self.phone=self.phone_hash=None
        self.pending_credentials=None;self.telegram_phase='idle'
        if self.telegram_lock:self.telegram_lock.release();self.telegram_lock=None

    async def repair_telegram(self, data):
        """Restore local API settings only for the existing verified Telegram identities."""
        async with self.lock:
            await self.disconnect_telegram()
            await self.ensure_stopped()
            if not self.status()['telegram_repair_available']:
                raise TelegramSetupError('telegram_session')
            settings = self.telegram_credentials(data)
            from .services import clear_telegram_startup_issue
            try:
                with FileLock(str(STATE/'runtime.lock'), timeout=0):
                    client = self.client_factory(str(STATE/'telegram'), settings['api_id'], settings['api_hash'],
                        device_model='Yordamchi Setup', flood_sleep_threshold=0)
                    try:
                        async with asyncio.timeout(25):
                            await client.connect()
                            me = await client.get_me()
                            if not me:
                                raise TelegramSetupError('telegram_session')
                            owner = me if me and me.id == CONFIG['owner_id'] else await client.get_entity(CONFIG.get('owner_username') or CONFIG['owner_id'])
                            if (not me or me.bot or owner.bot
                                    or me.id != CONFIG['agent_id'] or owner.id != CONFIG['owner_id']):
                                raise TelegramSetupError('telegram_identity')
                        private_json(STATE/'telegram.json', settings)
                        clear_telegram_startup_issue(STATE)
                    finally:
                        with contextlib.suppress(Exception):
                            await client.disconnect()
            except Timeout:
                raise ValueError('Telegram xizmati ishlayapti. U to‘xtagach qayta urinib ko‘ring.') from None
            except TelegramSetupError:
                raise
            except Exception:
                raise ValueError('Telegram sessiyasi tekshirilmadi. API ma’lumotlari va internetni tekshiring.') from None
            return {'phase':'connected'}

    def telegram_credentials(self, data):
        if not data.get('api_id') and not data.get('api_hash'):
            return credentials(STATE)
        return telegram_api_credentials(data.get('api_id'), data.get('api_hash'))

    async def telegram_code(self, data):
        async with self.lock:
            await self.disconnect_telegram();await self.ensure_stopped()
            try:
                settings = self.telegram_credentials(data)
            except TelegramSetupError as exc:
                raise ValueError(str(exc)) from None
            phone = data.get('phone') or settings.get('phone', '')
            if not isinstance(phone, str) or not re.fullmatch(r'\+[0-9]{7,15}', phone):
                raise ValueError('Telefon raqamini +998 kabi xalqaro kod bilan kiriting.')
            self.telegram_lock=FileLock(str(STATE/'runtime.lock'),timeout=0)
            try:
                self.telegram_lock.acquire()
                self.client=self.client_factory(str(STATE/'telegram'),settings['api_id'],settings['api_hash'],
                    device_model='Yordamchi Setup',flood_sleep_threshold=0)
                await asyncio.wait_for(self.client.connect(),30)
                self.phone=phone;self.expires=time.monotonic()+600
                # Keep existing working credentials until login and owner validation both succeed.
                self.pending_credentials={**settings, 'phone':phone}
                if await self.client.is_user_authorized():
                    me=await self.client.get_me()
                    if getattr(me,'phone',None) and str(me.phone).lstrip('+')!=phone.lstrip('+'):
                        raise ValueError('Bu nusxa boshqa yordamchi akkauntga ulangan. Uning telefonidan foydalaning yoki yangi alohida nusxa yarating')
                    self.telegram_phase='owner'
                    return {'phase':'owner'}
                sent=await asyncio.wait_for(self.client.send_code_request(phone),25)
                self.phone_hash=sent.phone_code_hash
                self.telegram_phase='code'
                return {'phase':'code'}
            except Timeout:
                await self.disconnect_telegram()
                raise ValueError('Telegram sessiyasi band. Boshqa A01 oynasidagi ulanishni yoki Telegram xizmatini to‘xtating.') from None
            except TimeoutError:
                await self.disconnect_telegram()
                raise ValueError('Telegram javob bermadi. Internetni tekshirib, kodni qayta so‘rang.') from None
            except FloodWaitError as exc:
                await self.disconnect_telegram();raise ValueError(f'Telegram kutishni so‘radi: {exc.seconds} soniya') from None
            except ValueError:
                await self.disconnect_telegram();raise
            except Exception:
                await self.disconnect_telegram();raise ValueError('Telegramga ulanib bo‘lmadi. API va telefonni tekshiring; boshqa nusxani to‘xtating') from None

    async def telegram_verify(self, data):
        async with self.lock:
            if not self.client or time.monotonic()>self.expires:
                await self.disconnect_telegram();raise ValueError('Login vaqti tugadi. Kodni qayta so‘rang')
            code=data.get('code','');password=data.get('password','')
            if not isinstance(code,str) or not isinstance(password,str) or len(code)>12 or len(password)>300:raise ValueError('Kod yoki parol noto‘g‘ri')
            try:
                if not await self.client.is_user_authorized():
                    if password:await self.client.sign_in(password=password)
                    else:await self.client.sign_in(self.phone,code=code.replace(' ',''),phone_code_hash=self.phone_hash)
                self.telegram_phase='owner'
                return {'phase':'owner'}
            except SessionPasswordNeededError:
                self.telegram_phase='password';return {'phase':'password'}
            except PhoneCodeExpiredError:
                await self.disconnect_telegram()
                raise ValueError('Telegram kodi eskirgan. Yangi kod so‘rang.') from None
            except FloodWaitError as exc:raise ValueError(f'Telegram: {exc.seconds} soniya kuting') from None
            except Exception:raise ValueError('Kod yoki ikki bosqichli parol noto‘g‘ri. Qayta tekshiring') from None

    async def telegram_owner(self, username):
        async with self.lock:
            if not isinstance(username,str) or username != 'me' and not re.fullmatch(r'@?[A-Za-z][A-Za-z0-9_]{3,31}',username):raise ValueError('Asosiy Telegram username’ini kiriting')
            if not self.client or time.monotonic()>self.expires:
                await self.disconnect_telegram();raise ValueError('Avval Telegram loginini bajaring')
            try:
                me = await self.client.get_me()
                owner = me if username == 'me' else await self.client.get_entity(username.lstrip('@'))
                if me.bot or getattr(owner,'bot',False) or (owner.id != me.id and not getattr(owner,'first_name',None)):
                    raise ValueError('Egasi sifatida inson akkauntini tanlang.')
                private_json(STATE/'telegram.json',self.pending_credentials)
                save_config({'agent_id':me.id,'agent_username':me.username or '',
                             'owner_id':owner.id,'owner_username':owner.username or username.lstrip('@')})
                from .services import clear_telegram_startup_issue
                clear_telegram_startup_issue(STATE)
            except ValueError:raise
            except Exception:raise ValueError('Asosiy akkaunt topilmadi. Username va kontaktni tekshiring') from None
            await self.disconnect_telegram()
            return {'phase':'connected'}

    async def voice(self, mode, key=''):
        if mode not in {'browser','gemini'}:raise ValueError('Ovoz rejimini tanlang')
        await self.ensure_stopped()
        if mode=='gemini':
            if not isinstance(key,str) or len(key)>500 or any(c in key for c in '\r\n\x00'):raise ValueError('Gemini kalitini tekshiring')
            candidate=key.strip() or os.environ.get('GEMINI_API_KEY')
            if not candidate:raise ValueError('Gemini API kalitini kiriting')
            def verify():
                from google import genai
                with genai.Client(api_key=candidate) as client:
                    client.models.get(model=CONFIG['transcription_model'])
            try:await asyncio.wait_for(asyncio.to_thread(verify),30)
            except Exception:raise ValueError('Gemini kaliti yoki modelga kirish tekshirilmadi. Kalit va loyihani tekshiring') from None
            if key:save_secret('GEMINI_API_KEY',key)
        save_config({'setup_voice_mode':mode,'live_voice_enabled':mode=='gemini','voice_note_replies':mode=='gemini'})
        return {'ok':True,'mode':mode}

    async def finish(self, start_service=False):
        if self.client:raise ValueError('Telegram loginini tugating yoki bekor qiling')
        if self.auth_task and not self.auth_task.done():raise ValueError('AI loginini tugating yoki bekor qiling')
        if not CONFIG.get('ai_connected'):raise ValueError('Avval AI hisobini ulang va tasdiqlang')
        if not CONFIG.get('ai_verified'):raise ValueError('Yakunlashdan oldin AI javobini sinash tugmasini bosing')
        from .onboarding import install_skill
        await asyncio.to_thread(install_skill)
        save_config({'setup_completed':True})
        if start_service:
            if not CONFIG.get('owner_id'):raise ValueError('Avval Telegramni ulang')
            from .services import start
            return await asyncio.to_thread(start)
        return {'ok':True}

    async def close(self):
        await self.cancel_auth();await self.disconnect_telegram()
