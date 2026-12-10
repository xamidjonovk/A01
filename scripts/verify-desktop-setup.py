"""Check the complete desktop wizard and the direct HTML fallback with simulated accounts."""
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
URL = (ROOT/'src/personal_agent/desktop/index.html').as_uri()
SCREEN = ROOT/'.state/desktop-check/onboarding.png'


def check(browser, platform):
    page = browser.new_page(viewport={'width':1280,'height':850})
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.goto(URL)
    page.get_by_text('A01 desktop ilovada ishlaydi').wait_for()
    assert not page.locator('.loading-surface').is_visible()

    state = {'desktop_completed':False,'auth':{},'provider':'openai-codex','ai_model':'gpt-6.1-terra',
             'ai_models':{'openai-codex':['gpt-6.1-terra','gpt-6-sol'],
                          'anthropic-subscription':['claude-sonnet-4-6','claude-opus-4-6']},
             'permissions':{},'platform':platform,'hermes_installed':False,'hermes_ready':False,'voice_provider':'gemini',
             'gemini_model':'gemini-3.8-live','openai_model':'gpt-realtime-2.1','google':{},
             'router_live_model':'openrouter/auto','router_stt':'stt/one','router_tts':'tts/one','router_voice':'Raya',
             'google_services':[],'deploy':{},'router_model':'openrouter/auto',
             'hermes_install':{'phase':'idle'}}
    events = []
    opened_settings = []
    finished = []
    voice_attempts = 0
    install_attempts = 0
    def invoke(action, data):
        nonlocal voice_attempts, install_attempts
        events.append(action)
        result = {}
        if action in ('setup-status', 'setup-runtime-status'):
            result = state
        elif action == 'setup-ai-prepare':
            install_attempts += 1
            if install_attempts == 1:
                state['hermes_install'] = {'phase':'running','completed':2,'total':9,
                                            'message':'Hermes manbasini yuklash','transferred':8388608}
            else:
                state.update(hermes_installed=True, hermes_ready=True,
                             hermes_install={'phase':'ready','completed':9,'total':9})
        elif action == 'setup-permission':
            state['permissions'][data['name']] = True
        elif action == 'setup-permission-settings':
            opened_settings.append(data['name'])
        elif action == 'setup-permission-all':
            state['permissions'].update(microphone=True, screen=True, control=True)
            result = state
        elif action == 'setup-ai-connect':
            if data['provider'] == 'openrouter':
                assert data['key'] == 'router-fixture-only'
                state.update(provider='openrouter', ai_connected=True, ai_verified=True)
            elif data['provider'] == 'anthropic-subscription':
                assert data['consent'] and not data['key']
                state['auth'] = {'phase':'waiting','provider':'anthropic',
                                 'urls':['https://claude.ai/oauth/authorize']}
            else:
                assert data['provider'] == 'openai-codex'
                state['auth'] = {'phase':'waiting','provider':'openai-codex','code':'HEL0-TEST',
                                 'urls':['https://auth.openai.com/codex/device']}
        elif action == 'setup-ai-auth-code':
            assert data['code'] == 'claude-fixture-code'
            state.update(provider='anthropic', ai_auth_mode='oauth', ai_connected=True, ai_verified=False,
                         ai_model='claude-sonnet-4-6',
                         auth={'phase':'connected','provider':'anthropic'})
        elif action == 'setup-ai-model':
            assert (data['provider'],data['model']) in {('openai-codex','gpt-6-sol'),('anthropic-subscription','claude-opus-4-6')}
            state.update(ai_model=data['model'], ai_verified=True)
        elif action == 'setup-ai-test':
            state.update(ai_verified=True, ai_check={})
            result = {'text':'Salom!'}
        elif action == 'setup-voice':
            if data['provider'] == 'openrouter':
                assert state['router']
                state.update(voice_provider='openrouter', voice_ready=True, voice_key_present=True)
                return {'ok':True,'result':{}}
            assert data['provider']=='gemini'
            assert data['model']=='gemini-3.8-live'
            assert data['key']=='AQ.fixture.test'
            voice_attempts += 1
            if voice_attempts == 1:
                return {'ok':False,'error':'Sinov ulanish xatosi'}
            state.update(voice_ready=True, voice_key_present=True)
        elif action == 'setup-router-models':
            result = [{'id':'openrouter/auto','name':'OpenRouter Auto'}, {'id':'chat/vision','name':'Vision'}]
        elif action == 'setup-router-audio-models':
            result = {'stt':[{'id':'stt/one','name':'STT One'}, {'id':'stt/two','name':'STT Two'}],
                      'tts':[{'id':'tts/one','name':'TTS One','voices':['Raya']},
                             {'id':'tts/two','name':'TTS Two','voices':['Nova','Nodir']}]}
        elif action == 'setup-router-speech':
            assert data == {'key':'sk-or-fixture', 'stt':'stt/two', 'tts':'tts/two', 'speaker':'Nodir',
                            'live_model':'chat/vision', 'environment':'local'}
            state.update(router=True, router_live_model=data['live_model'], router_stt=data['stt'],
                         router_tts=data['tts'], router_voice=data['speaker'])
        elif action == 'setup-chat-speech':
            assert data['provider']=='openrouter' and state['router']
            state['chat_speech_provider'] = 'openrouter'
        elif action == 'setup-bot':
            assert data['key']=='fixture-only'
            result = {'link':'https://t.me/example_bot?start=fixture'}
        elif action == 'setup-bot-pair':
            state['bot'] = 'example_bot'
            result = {'paired':True}
        elif action == 'setup-telegram-verify':
            state['telegram_phase'] = 'idle'
            return {'ok':False,'error':'Telegram kodi eskirgan. Yangi kod so‘rang.'}
        elif action == 'setup-telegram-code':
            state['telegram_phase'] = 'owner'
        elif action == 'setup-telegram-owner':
            assert data['username'] == 'me'
            state.update(telegram_connected=True, telegram_phase='idle')
        elif action == 'setup-telegram-autostart':
            state['telegram_autostart'] = data['enabled']
        elif action == 'setup-google':
            state['google'] = {'phase':'waiting', 'url':'https://accounts.google.com/o/oauth2/v2/auth'}
        elif action == 'setup-google-cancel':
            state['google'] = {}
        elif action == 'setup-instagram-connect':
            assert data == {'environment': 'local', 'login': 'facebook', 'key': 'fixture-token', 'account': '42'}
            state['instagram'] = True
            state['instagram_login'] = 'facebook'
        elif action == 'setup-instagram-login':
            assert not data['switch_account']
            state['instagram'] = True
        elif action == 'setup-instagram-profile':
            result = {'profile': {'username': 'fixture_brand', 'followers_count': 240},
                      'posts': {'items': [{'id': '123', 'caption': 'Sinov posti'}]},
                      'login': state.get('instagram_login', 'instagram')}
        elif action == 'setup-instagram-prepare':
            assert data['url'] == 'https://example.com/photo.jpg'
            result = {'username':'fixture_brand', 'container':'987', 'kind':'photo', 'caption': data['caption'],
                      'label':'example.com/photo.jpg', 'phase':'prepared'}
        elif action == 'setup-instagram-finish':
            assert data['container'] == '987' and data['publish'] is True
            result = {'username':'fixture_brand', 'container':'987', 'kind':'photo', 'label':'example.com/photo.jpg',
                      'phase':'published', 'permalink':'https://www.instagram.com/p/fixture/'}
        elif action == 'setup-instagram-comments':
            assert data['media'] == '123'
            result = {'items': [{'id':'42', 'text':'Narx qancha?', 'from':{'username':'visitor'}}]}
        elif action == 'setup-instagram-rule':
            assert data['media'] == '123' and data['keyword'] == 'narx'
            result = {'enabled': True, 'keyword': data['keyword'], 'sent': 0}
        elif action == 'setup-finish':
            finished.append({name:data[name] for name in ('start_bot','start_telegram')})
            state['desktop_completed'] = True
        elif action == 'runtime-start':
            assert data['environment'] == 'local'
            state.update(telegram_running=True, telegram_ready=True)
        elif action == 'live-status':
            result = {'phase':'idle','mode':'voice','events':[]}
        elif action == 'chat-voice-start':
            result = {'seconds':10}
        elif action == 'chat-voice-finish':
            result = {'text':'Ovozli sinov'}
        elif action == 'hud-chat':
            assert data['text']=='Ovozli sinov'
            result = {'text':'Sinov javobi.'}
        elif action == 'chat-speak':
            assert data['text']=='Sinov javobi.'
            result = {'audio':'AA=='}
        elif action == 'poll':
            return {'ok':True,'environments':{},'operation':None}
        return {'ok':True,'result':result}

    page.expose_function('fixtureBridge', invoke)
    page.add_init_script('window.pywebview={api:{invoke:(a,b)=>window.fixtureBridge(a,b)}}')
    page.add_init_script("""window.Audio = class extends EventTarget {
        play() { return Promise.resolve(); }
        pause() {}
    };""")
    page.reload()
    dialog = page.locator('#desktop-setup')
    page.wait_for_function("document.body.dataset.setupReady === 'true'")
    assert not dialog.is_visible()
    background = page.locator('.workspace > [data-runtime-bar]')
    background.get_by_text('22% · 2/9 bosqich').wait_for()
    page.locator('#first-setup').click()
    dialog.wait_for()
    SCREEN.parent.mkdir(parents=True,exist_ok=True)
    page.screenshot(path=SCREEN.with_stem(f'onboarding-{platform}'))
    next_step = page.locator('#setup-next')
    back = page.locator('#setup-back')
    assert page.locator('#setup-progress [aria-current=step]').inner_text() == '1. AI hisobi'
    assert next_step.is_disabled()
    assert not dialog.get_by_role('button',name='AI javobini sinash').is_visible()
    dialog.get_by_text('22% · 2/9 bosqich').wait_for()
    dialog.get_by_text('8 MB yuklandi').wait_for()
    assert dialog.get_by_role('progressbar').evaluate('(p) => p.value') == 22
    dialog.get_by_text('ChatGPT obunasi · Ulanmagan.', exact=False).wait_for()
    state.update(voice_ready=True, voice_key_present=True)
    dialog.get_by_role('button',name='Keyinroq').click()
    page.locator('.workspace > [data-runtime-bar]').get_by_text('22% · 2/9 bosqich').wait_for()
    background.get_by_role('button', name='Ulanishlar').click()
    dialog.locator('[data-setup-view=voice]').get_by_text('Gemini Live').wait_for()
    assert dialog.locator('[data-setup-view=voice] [data-icon=ready]').is_visible()
    assert dialog.locator('[data-setup-state=ai]').inner_text() == 'Ulanmagan'
    assert dialog.locator('[data-setup-view=ai] [data-icon=attention]').is_visible()
    dialog.locator('[data-setup-view=voice]').click()
    state['hermes_install'] = {'phase':'running','completed':3,'total':9,'message':'Python muhitini tayyorlash'}
    dialog.get_by_text('33% · 3/9 bosqich').wait_for()
    assert dialog.get_by_role('button', name='Jonli ulanishni tekshirish').is_enabled()
    back.click()
    dialog.locator('[data-setup-view=ai]').click()
    state['hermes_install'] = {'phase':'error','completed':2,'total':9,'error':'Sinov o‘rnatish xatosi'}
    dialog.get_by_text('Sinov o‘rnatish xatosi').wait_for()
    assert page.get_by_role('button',name='ChatGPT’ga kirish').is_disabled()
    page.get_by_role('button',name='Qayta urinib ko‘rish').click()
    page.wait_for_function("document.querySelector('[data-setup-action=connect-ai]').disabled === false")
    dialog.get_by_text('100% · AI hisobi ulanmagan').wait_for()
    dialog.get_by_role('button',name='Yopish',exact=True).click()
    state.update(voice_ready=False, voice_key_present=False)
    assert page.locator('#agent-studio').is_visible() and 'setup-finish' not in events
    page.locator('#first-setup').click()
    page.get_by_role('button',name='ChatGPT’ga kirish').click()
    page.get_by_text('HEL0-TEST').wait_for()
    page.get_by_role('button',name='ChatGPT sahifasini ochish').click()
    assert 'setup-open-link' in events
    assert next_step.is_disabled()
    state.update(ai_connected=True, auth={'phase':'connected'}, ai_check={'phase':'running'})
    dialog.get_by_text('AI javobi tekshirilmoqda…').wait_for()
    assert not dialog.get_by_role('button',name='AI javobini sinash').is_visible()
    state['ai_check'] = {'phase':'error','message':'Model javobi kechikdi. Qayta sinang.'}
    dialog.get_by_text('Model javobi kechikdi. Qayta sinang.').wait_for()
    page.get_by_role('button',name='AI javobini sinash').click()
    dialog.get_by_text('100% · Vazifalar tayyor').wait_for()
    dialog.get_by_label('Standart model').select_option('gpt-6-sol')
    dialog.get_by_role('button',name='Modelni saqlash').click()
    page.get_by_text('Standart model saqlandi.').wait_for()
    next_step.click()
    page.get_by_role('heading',name='Kompyuter ruxsatlari').wait_for()
    assert page.locator('#setup-progress [aria-current=step]').inner_text() == '2. Kompyuter ruxsatlari'
    dialog.get_by_role('button',name='Kompyuter ruxsatlarini tekshirish').click()
    page.get_by_text('Ruxsatlar tekshirildi.').wait_for()
    assert dialog.get_by_role('checkbox',name='Kursor va klaviatura').is_checked()
    next_step.click()
    dialog.get_by_role('heading',name='Ulanishlar').wait_for()
    assert page.locator('#setup-progress [aria-current=step]').inner_text() == '3. Ulanishlar'
    assert next_step.is_enabled()
    page.screenshot(path=SCREEN.with_stem(f'connections-{platform}'))
    page.set_viewport_size({'width':360,'height':560})
    assert dialog.evaluate('(el) => el.scrollWidth <= el.clientWidth && el.getBoundingClientRect().bottom <= innerHeight')
    page.screenshot(path=SCREEN.with_stem(f'connections-{platform}-compact'))
    page.set_viewport_size({'width':1280,'height':850})
    dialog.locator('[data-setup-view=permissions]').click()
    panes = {'Microphone sozlamalari': 'microphone', 'Screen & System Audio Recording sozlamalari': 'screen',
             'Accessibility sozlamalari': 'control'} if platform == 'darwin' else {
                 'Mikrofon sozlamalarini ochish': 'microphone', 'Ovoz qurilmalari sozlamalari': 'sound'}
    for label in panes:
        dialog.get_by_role('button', name=label, exact=True).click()
        page.wait_for_function("!document.querySelector('#setup-panel').hasAttribute('aria-busy')")
    assert opened_settings == list(panes.values())
    wake = page.get_by_role('checkbox',name='Qarsak bilan uyg‘otish',exact=True)
    wake.click()
    page.get_by_text('Ruxsat tekshirildi.').wait_for()
    assert wake.is_checked()
    back.click()
    dialog.locator('[data-setup-view=voice]').click()
    key = dialog.get_by_label('Jonli ovoz API kaliti',exact=True)
    key.fill('AQ.fixture.test')
    page.get_by_role('button',name='Jonli ulanishni tekshirish').click()
    page.get_by_text('Sinov ulanish xatosi').wait_for()
    assert key.input_value() == 'AQ.fixture.test'
    assert next_step.is_hidden()
    page.get_by_role('button',name='Jonli ulanishni tekshirish').click()
    page.get_by_text('Jonli ulanish tasdiqlandi.').wait_for()
    assert key.input_value() == ''
    back.click()
    assert dialog.locator('[data-setup-state=voice]').inner_text() == 'Ulangan'
    assert dialog.locator('[data-setup-view=voice] [data-icon=ready]').is_visible()
    dialog.locator('[data-setup-view=bot]').click()
    page.get_by_label('Bot tokeni',exact=True).fill('fixture-only')
    page.get_by_role('button',name='Bot tokenini tekshirish').click()
    page.get_by_role('button',name='Bog‘lanishni tekshirish').click()
    state['telegram_phase'] = 'code'
    page.get_by_text('Bot ulangan · @example_bot').wait_for()
    back.click()
    dialog.locator('[data-setup-view=telegram]').click()
    dialog.get_by_label('Telegram tasdiqlash kodi').fill('12345')
    dialog.get_by_role('button',name='Tasdiqlash',exact=True).click()
    dialog.get_by_text('Telegram kodi eskirgan. Yangi kod so‘rang.').wait_for()
    dialog.get_by_label('Telegram API ID').fill('12345')
    dialog.get_by_label('Telegram API Hash').fill('a' * 32)
    dialog.get_by_label('Telegram akkauntining telefoni').fill('+15550001111')
    dialog.get_by_role('button',name='Telegram kodini olish').click()
    dialog.get_by_role('button',name='Shu akkauntdan foydalanish').click()
    dialog.get_by_text('Telegram akkaunti ulangan.', exact=False).wait_for()
    auto = dialog.get_by_role('checkbox', name='A01 ochilganda Telegram akkauntini ishga tushirish')
    assert auto.is_checked()
    auto.uncheck()
    dialog.get_by_text('Telegram ishga tushirish sozlamasi saqlandi.').wait_for()
    assert state['telegram_autostart'] is False
    back.click()
    telegram = dialog.get_by_role('checkbox',name='Telegram akkaunt xizmatini hozir ishga tushirish')
    assert telegram.is_checked()
    telegram.uncheck()
    state['google_services'] = ['gmail']
    page.wait_for_function("document.querySelector('[data-setup-state=accounts]').textContent === 'Ulangan'")
    assert dialog.locator('[data-setup-view=accounts] [data-icon=ready]').is_visible()
    assert dialog.locator('[data-setup-view=instagram] [data-icon=attention]').is_visible()
    dialog.locator('[data-setup-view=accounts]').click()
    dialog.get_by_role('button',name='Google hisobini ulash').click()
    dialog.get_by_role('button',name='Google kirish sahifasini ochish').wait_for()
    dialog.get_by_role('button',name='Google kirishini bekor qilish').click()
    dialog.get_by_role('button',name='Google kirish sahifasini ochish').wait_for(state='hidden')
    back.click()
    assert not telegram.is_checked()
    dialog.locator('[data-setup-view=server]').click()
    dialog.get_by_text('VPS’ga o‘rnatish',exact=True).wait_for()
    back.click()
    next_step.click()
    dialog.wait_for(state='hidden')
    assert finished == [{'start_bot': True, 'start_telegram': False}]
    page.reload()
    page.wait_for_function("document.body.dataset.setupReady === 'true'")
    assert not dialog.is_visible()
    page.locator('#navigation a[href="#settings"]').click()
    permission = page.locator('[data-desktop-connection=permissions]')
    permission.locator('[data-icon=ready]').wait_for()
    assert permission.locator('strong').evaluate("(node) => parseFloat(getComputedStyle(node).fontSize) >= 16")
    assert permission.evaluate('(node) => node.closest(".setup-connection").offsetHeight >= 44')
    page.screenshot(path=SCREEN.with_stem(f'settings-{platform}'))
    page.set_viewport_size({'width':360,'height':560})
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    permission.focus()
    page.keyboard.press('Enter')
    dialog.get_by_role('heading', name='Kompyuter ruxsatlari').wait_for()
    page.keyboard.press('Escape')
    assert permission.evaluate('(node) => node === document.activeElement')
    page.set_viewport_size({'width':1280,'height':850})
    page.locator('#navigation a[href="#agent"]').click()
    page.evaluate("window.dispatchEvent(new Event('setup-telegram-account'))")
    dialog.get_by_role('button',name='Telegram xizmatini ishga tushirish').click()
    dialog.get_by_text('Telegram xabar va qo‘ng‘iroqlarni qabul qilyapti.').wait_for()
    assert 'runtime-start' in events
    page.keyboard.press('Escape')
    page.evaluate("window.dispatchEvent(new Event('setup-connections'))")
    dialog.locator('[data-setup-view=ai]').click()
    dialog.get_by_label('AI xizmati').select_option('anthropic-subscription')
    usage = dialog.get_by_role('button',name='Claude foydalanish sozlamalarini ochish')
    assert usage.get_attribute('data-url') == 'https://claude.ai/settings/usage'
    dialog.get_by_role('checkbox',name='Claude Max va qo‘shimcha kreditdan foydalanishni tasdiqlayman').check()
    dialog.get_by_role('button',name='Claude hisobiga kirish').click()
    dialog.get_by_label('Claude tasdiqlash kodi').fill('claude-fixture-code')
    dialog.get_by_role('button',name='Kodni tasdiqlash').click()
    dialog.get_by_role('button',name='AI javobini sinash').click()
    dialog.get_by_text('AI javobi tekshirildi.').wait_for()
    dialog.get_by_label('Standart model').select_option('claude-opus-4-6')
    dialog.get_by_role('button',name='Modelni saqlash').click()
    page.get_by_text('Standart model saqlandi.').wait_for()
    assert events.count('setup-ai-connect') == 2
    dialog.get_by_label('AI xizmati').select_option('openrouter')
    dialog.get_by_label('API kaliti', exact=True).fill('router-fixture-only')
    dialog.get_by_role('button',name='Kalitni ulash va sinash').click()
    dialog.get_by_text('AI javobi tekshirildi.').wait_for()
    back.click()
    dialog.locator('[data-setup-view=voice]').click()
    dialog.get_by_label('Jonli suhbat xizmati').select_option('openrouter')
    router = dialog.locator('#router-voice-settings')
    router.get_by_label('Jonli suhbat modeli').select_option('chat/vision')
    router.get_by_label('Ovozni matnga aylantirish (STT)').select_option('stt/two')
    router.get_by_label('Matnni ovozga aylantirish (TTS)').select_option('tts/two')
    router.get_by_label('Gapiruvchi ovoz').select_option('Nodir')
    router.get_by_label('OpenRouter API kaliti').fill('sk-or-fixture')
    router.get_by_role('button',name='OpenRouter ovozini saqlash').click()
    page.get_by_text('OpenRouter modellari saqlandi.').wait_for()
    dialog.get_by_role('button',name='Jonli ulanishni tekshirish').click()
    page.get_by_text('OpenRouter jonli suhbatga ulandi.').wait_for()
    dialog.locator('#chat-voice-settings summary').click()
    dialog.get_by_label('Chat ovozi xizmati').select_option('openrouter')
    dialog.get_by_role('button',name='Chat ovozini saqlash').click()
    page.get_by_text('Chat ovozi saqlandi.').wait_for()
    back.click()
    dialog.locator('[data-setup-view=voice]').click()
    assert router.get_by_label('Gapiruvchi ovoz').input_value() == 'Nodir'
    assert dialog.get_by_label('Chat ovozi xizmati').input_value() == 'openrouter'
    page.set_viewport_size({'width':360,'height':560})
    assert dialog.evaluate('(el) => el.scrollWidth <= el.clientWidth && el.getBoundingClientRect().bottom <= innerHeight')
    page.screenshot(path=SCREEN.with_stem(f'voice-{platform}-compact'))
    dialog.get_by_role('button',name='Yopish').click()
    page.get_by_role('button',name='Ovoz yozish',exact=True).click()
    page.get_by_role('button',name='Yozishni tugatish').click()
    page.wait_for_function("document.querySelector('#hud-chat-text').value === 'Ovozli sinov'")
    page.locator('#hud-chat-form').get_by_role('button', name='Yuborish').click()
    answer = page.locator('#agent-chat-history li').last
    answer.get_by_role('button',name='Tinglash').click()
    answer.get_by_role('button',name='To‘xtatish').click()
    assert 'chat-speak' in events and 'chat-voice-finish' in events
    page.set_viewport_size({'width':1280,'height':850})
    page.locator('#navigation a[href="#settings"]').click()
    page.locator('[data-desktop-connection=instagram]').click()
    dialog.get_by_role('heading', name='Instagram studiyasi').wait_for()
    assert not dialog.get_by_label('Meta tokeni').is_visible()
    dialog.get_by_role('button',name='Instagram orqali kirish').click()
    dialog.get_by_text('@fixture_brand', exact=True).wait_for()
    assert 'setup-instagram-login' in events
    assert not dialog.get_by_role('button',name='Instagram orqali kirish').is_visible()
    dialog.get_by_role('button', name='Qayta ulash').click()
    dialog.get_by_text('Ulanish bo‘yicha yordam', exact=True).click()
    dialog.get_by_text('Tayyor Meta tokeni bilan ulash', exact=True).click()
    account = dialog.get_by_label('Instagram hisob ID’si (ixtiyoriy)')
    assert not account.is_visible()
    dialog.get_by_label('Token turi').select_option('facebook')
    account.fill('42')
    dialog.get_by_label('Meta tokeni').fill('fixture-token')
    dialog.get_by_role('button', name='Ulanishni tekshirish va saqlash').click()
    dialog.get_by_text('Instagram hisobi ulandi.', exact=True).wait_for()
    assert 'setup-instagram-connect' in events and account.input_value() == ''
    dialog.get_by_role('button',name='Nashr',exact=True).click()
    dialog.get_by_label('Media havolasi').fill('https://example.com/photo.jpg')
    dialog.get_by_label('Post yoki Reel matni').fill('Tasdiqlanadigan matn')
    dialog.get_by_role('button',name='Nashr uchun tayyorlash').click()
    dialog.get_by_text('Qoralama tayyorlandi',exact=False).wait_for()
    assert 'setup-instagram-finish' not in events
    dialog.get_by_role('button',name='Instagram’da e’lon qilish').click()
    dialog.get_by_role('button',name='Instagram’dagi nashrni ochish').wait_for()
    dialog.get_by_role('button',name='Izohlar',exact=True).click()
    dialog.locator('[name=comment-media]').select_option('123')
    dialog.get_by_role('button',name='Izohlarni ko‘rish').click()
    dialog.get_by_text('Narx qancha?').wait_for()
    dialog.get_by_text('Avtomatik javob',exact=True).click()
    dialog.get_by_label('Kalit so‘z yoki ibora').fill('narx')
    dialog.get_by_label('Ommaviy javob matni',exact=True).fill('Narxlar saytimizda.')
    dialog.get_by_role('button',name='Shu post uchun avtojavobni yoqish',exact=True).click()
    dialog.get_by_text('Avtojavob yangi izohlar uchun yoqildi.',exact=True).wait_for()
    page.screenshot(path=SCREEN.with_stem(f'instagram-{platform}'))
    dialog.get_by_role('button',name='Montaj',exact=True).click()
    assert dialog.get_by_role('button',name='Montaj',exact=True).get_attribute('aria-pressed') == 'true'
    assert not dialog.locator('[data-ig-feedback]').is_visible()
    page.set_viewport_size({'width':360,'height':560})
    assert dialog.evaluate('(el) => el.scrollWidth <= el.clientWidth && el.getBoundingClientRect().bottom <= innerHeight')
    page.screenshot(path=SCREEN.with_stem(f'instagram-{platform}-compact'))
    assert not errors, errors
    page.close()

    # A verified AI session can finish setup without opening any optional service.
    state.update(desktop_completed=False, bot='', telegram_connected=False, telegram_running=False)
    page = browser.new_page()
    page.expose_function('fixtureBridge', invoke)
    page.add_init_script('window.pywebview={api:{invoke:(a,b)=>window.fixtureBridge(a,b)}}')
    page.goto(URL)
    page.locator('#first-setup').click()
    page.get_by_role('button',name='Davom etish').click()
    page.get_by_role('button',name='A01’ni ochish').click()
    page.locator('#desktop-setup').wait_for(state='hidden')
    assert finished[-1] == {'start_bot': False, 'start_telegram': False}
    page.close()


if __name__ == '__main__':
    with sync_playwright() as runtime:
        chromium_options = {'channel':'msedge'} if sys.platform == 'win32' else {}
        for engine, options, platform in [(runtime.chromium, chromium_options, 'win32'), (runtime.webkit, {}, 'darwin')]:
            browser = engine.launch(**options)
            try:
                check(browser, platform)
                print(f'{engine.name}: AI onboarding, optional services, compact layout and reopening passed')
            finally:
                browser.close()
