const instagramStudio = (() => {
  const panels = {
    profile: 'Hisob va tahlil', publish: 'Nashr', comments: 'Izohlar', video: 'Montaj', smm: 'SMM',
  };
  const kinds = {
    photo: 'Rasm', reel: 'Reel', carousel: 'Karusel',
    'story-photo': 'Story · rasm', 'story-video': 'Story · video',
  };
  const names = {
    reach: 'Qamrov', views: 'Ko‘rishlar', total_interactions: 'Jami faollik', saved: 'Saqlashlar',
    shares: 'Ulashishlar', followers_count: 'Obunachilar', follows_count: 'Kuzatilmoqda',
    media_count: 'Nashrlar', like_count: 'Layklar', comments_count: 'Izohlar',
  };
  const button = (label, action, extra = '') =>
    '<button type="button" class="button' + (['publish', 'login'].includes(action) ? ' primary' : '') +
    '" data-ig-action="' + action + '" ' + extra + '>' + label + '</button>';
  const select = (field, options) => '<select name="' + field + '">' + Object.entries(options).map(
    ([value, name]) => '<option value="' + value + '">' + name + '</option>').join('') + '</select>';
  const markup = () => `<section class="instagram-studio" aria-label="Instagram studiyasi">
    <div class="instagram-tabs" role="group" aria-label="Instagram vositalari">
      ${Object.entries(panels).map(([id, label]) => button(label, 'tab',
        'data-tab="' + id + '" aria-pressed="' + (id === 'profile') + '"')).join('')}
    </div>
    <p data-ig-feedback role="status" tabindex="-1"></p>
    <section data-ig-panel="profile" aria-label="Hisob va tahlil">
      <div class="instagram-connect" data-ig-login>
        <h3>Instagram hisobini ulang</h3>
        <p>Profil, nashr va izohlarni boshqarish uchun brauzerda professional Instagram hisobingizga ruxsat bering.</p>
        ${button('Instagram orqali kirish', 'login')}
        ${button('Bekor qilish', 'login-cancel', 'hidden')}
        <details>
          <summary>Ulanish bo‘yicha yordam</summary>
          <p>Instagram’da <b>Sozlamalar → Hisob turi va vositalari</b> orqali Creator yoki Business turini tanlash mumkin.</p>
          <p>Meta so‘rasa, hisobingiz turgan biznes portfolioni va bitta Instagram profilini tanlang.</p>
          <button type="button" class="setup-link" data-url="https://help.instagram.com/502981923235522">Instagram qo‘llanmasi</button>
          <details><summary>Tayyor Meta tokeni bilan ulash</summary>
            <label>Token turi ${select('login', {
              instagram: 'Instagram tokeni',
              facebook: 'Facebook Login (Page yoki tizim foydalanuvchisi tokeni)',
            })}</label>
            <label>Meta tokeni <input name="token" type="password" autocomplete="off"></label>
            <div data-ig-facebook-account hidden>
              <label>Instagram hisob ID’si (ixtiyoriy)
                <input name="account" inputmode="numeric" maxlength="32" autocomplete="off">
                <small>Hisob avtomatik topilmasa yoki bir nechta hisob chiqsa, Meta’dagi professional Instagram hisob ID’sini kiriting.</small>
              </label>
            </div>
            ${button('Ulanishni tekshirish va saqlash', 'connect')}
          </details>
        </details>
      </div>
      <div data-ig-profile></div>
      ${button('Qayta ulash', 'reconnect', 'hidden')}
      <details data-ig-disconnect hidden><summary>Hisobni uzish</summary>
        <p>Saqlangan token, faol avtojavob qoidasi va nashr qoralamasi shu kompyuterdan olib tashlanadi.</p>
        ${button('Hisobni uzishni tasdiqlash', 'disconnect')}
      </details>
      <div data-ig-profile-actions hidden>
        ${button('Profilni yangilash', 'profile')}
        ${button('Profil ko‘rsatkichlari', 'insights')}
        <div data-ig-insights></div>
        <div class="instagram-posts">
          <label>Post bo‘yicha tahlil <select name="insights-media"><option value="">Post tanlang</option></select></label>
          ${button('Post ko‘rsatkichlari', 'post-insights')}
        </div>
      </div>
    </section>
    <section data-ig-panel="publish" aria-label="Nashr" hidden>
      <label>Kontent turi ${select('kind', kinds)}</label>
      <label>Media havolasi <textarea name="url" rows="2" placeholder="https://…"></textarea>
        <small>Rasm uchun ochiq JPEG havolasi. Karuselda har qatorda bittadan havola yozing, video havolasidan oldin «video » qo‘shing.</small></label>
      <div class="instagram-actions">
        ${button('Mahalliy video tanlash', 'choose-publish')}
        ${button('Fayl tanlovini bekor qilish', 'clear-video')}
      </div>
      <p data-ig-publish-file></p>
      <label>Post yoki Reel matni <textarea name="caption" rows="3" maxlength="2200"></textarea></label>
      <label>Rasmning muqobil matni <input name="alt" maxlength="1000"></label>
      ${button('Nashr uchun tayyorlash', 'prepare')}
      <div class="instagram-draft" data-ig-draft hidden></div>
      <div data-ig-approval hidden>
        ${button('Meta holatini tekshirish', 'check-draft')}
        ${button('Instagram’da e’lon qilish', 'publish')}
        ${button('Qoralamani bekor qilish', 'discard')}
      </div>
    </section>
    <section data-ig-panel="comments" aria-label="Izohlar" hidden>
      <label>Post <select name="comment-media"><option value="">Post tanlang</option></select></label>
      ${button('Izohlarni ko‘rish', 'comments')}
      ${button('Izoh yozishni yopish', 'comments-off')}
      ${button('Izoh yozishni ochish', 'comments-on')}
      ${button('Ko‘proq post', 'more-posts', 'hidden')}
      <div data-ig-comments></div>
      ${button('Ko‘proq izoh', 'more-comments', 'hidden')}
      <details>
        <summary>Avtomatik javob</summary>
        <p>A01 ochiq turganda tanlangan postga yozilgan yangi izohlar tekshiriladi.</p>
        <label>Kalit so‘z yoki ibora <input name="keyword" maxlength="65" placeholder="Masalan, narxi"></label>
        <label>Ommaviy javob matni <textarea name="reply" rows="3" maxlength="1000"></textarea></label>
        ${button('Shu post uchun avtojavobni yoqish', 'rule')}
        ${button('Avtojavobni to‘xtatish', 'stop-rule')}
        <p data-ig-rule></p>
      </details>
    </section>
    <section data-ig-panel="video" aria-label="Montaj" hidden>
      ${button('Manba video tanlash', 'choose-edit')}
      <p data-ig-source></p>
      <div class="instagram-columns">
        <label>Boshlanish · soniya <input name="start" type="number" min="0" step=".1" value="0"></label>
        <label>Tugash · soniya <input name="end" type="number" min="0" step=".1" placeholder="Videoning oxiri"></label>
      </div>
      <label>Kadr ${select('framing', {crop: '9:16 · qirqib to‘ldirish', fit: '9:16 · butun kadrni sig‘dirish'})}</label>
      <label class="setup-check"><input name="mute" type="checkbox"> Ovozni olib tashlash</label>
      ${button('1080 × 1920 MP4 eksport qilish', 'render')}
      <p data-ig-export></p>
      <div data-ig-export-actions hidden>
        ${button('Eksportni ochish', 'open-file')}
        ${button('Reel qoralamasiga o‘tkazish', 'use-export')}
      </div>
    </section>
    <section data-ig-panel="smm" aria-label="SMM" hidden>
      <label>Vazifa ${select('mode', {calendar: '7 kunlik kontent rejasi', reel: 'Reel ssenariysi va montaj rejasi', audit: 'Profil auditi va marketing sinovlari', caption: 'Post matni', carousel: 'Karusel slaydlari',
        story: 'Story ketma-ketligi', replies: 'Izohlarni saralash va javob qoralamalari', repurpose: 'Bir mavzuni turli formatga moslash'})}</label>
      <label>Brend, auditoriya va maqsad <textarea name="brief" rows="5" maxlength="2200"></textarea></label>
      <label class="setup-check"><input name="include-profile" type="checkbox"> Ulangan profil statistikasidan foydalanish</label>
      ${button('SMM qoralamasini yaratish', 'plan')}
      <pre data-ig-plan></pre>
    </section>
  </section>`;

  function mount(root, connected) {
    const find = selector => root.querySelector(selector);
    const input = name => find('[name="' + name + '"]');
    const value = name => input(name).value.trim();
    const show = (selector, text) => { find(selector).textContent = text; };
    const feedback = find('[data-ig-feedback]');
    const api = (action, args = {}) => rpc('setup-instagram-' + action, {environment:'local', ...args});
    const status = (text, error = false) => {
      feedback.textContent = text;
      feedback.toggleAttribute('data-error', error);
    };
    const selected = () => value('comment-media');
    let profile, draft, source, output, publishFile, postCursor, commentCursor, busy = false;
    let posts = [], comments = [];
    const loginPanel = find('[data-ig-login]');
    const loginButton = find('[data-ig-action=login]');
    const cancelButton = find('[data-ig-action=login-cancel]');
    const reconnectButton = find('[data-ig-action=reconnect]');
    const syncAccountField = () => {
      find('[data-ig-facebook-account]').hidden = value('login') !== 'facebook';
    };
    input('login').addEventListener('change', syncAccountField);
    loginPanel.hidden = connected;
    find('[data-ig-disconnect]').hidden = !connected;
    const changeTab = name => {
      if (!profile && ['publish', 'comments'].includes(name)) {
        changeTab('profile');
        status('Davom etish uchun Instagram hisobini ulang.');
        loginButton.focus();
        return;
      }
      root.querySelectorAll('[data-tab]').forEach(node => node.setAttribute('aria-pressed', String(node.dataset.tab === name)));
      root.querySelectorAll('[data-ig-panel]').forEach(node => { node.hidden = node.dataset.igPanel !== name; });
      status('');
      root.closest('#setup-scroll')?.scrollTo(0, 0);
    };
    const counts = (target, stats) => {
      find(target).innerHTML = '<dl class="instagram-metrics">' + stats.map(([key, amount]) =>
        '<div><dt>' + esc(names[key] || key) + '</dt><dd>' +
        (typeof amount === 'number' ? new Intl.NumberFormat('uz-UZ').format(amount) : '—') + '</dd></div>').join('') + '</dl>';
    };
    const fillPosts = () => {
      for (const field of ['comment-media', 'insights-media']) {
        const select = input(field), keep = select.value;
        select.replaceChildren(new Option('Post tanlang', ''), ...posts.map(post => new Option(
          [post.timestamp?.slice(0,10), post.media_product_type || post.media_type,
           post.caption?.split('\n')[0]?.slice(0, 55)].filter(Boolean).join(' · '), post.id)));
        select.value = posts.some(post => post.id === keep) ? keep : '';
      }
      find('[data-ig-action=more-posts]').hidden = !postCursor;
    };
    const loadProfile = async (more = false) => {
      const result = await api('profile', {cursor: more ? postCursor : null});
      profile = result.profile;
      loginPanel.hidden = true;
      reconnectButton.hidden = false;
      find('[data-ig-profile-actions]').hidden = false;
      find('[data-ig-disconnect]').hidden = false;
      input('login').value = result.login === 'facebook' ? 'facebook' : 'instagram';
      syncAccountField();
      postCursor = result.posts.next;
      posts = more ? [...posts, ...result.posts.items.filter(row => !posts.some(old => old.id === row.id))] : result.posts.items;
      counts('[data-ig-profile]', Object.keys(names).filter(key => key.endsWith('_count') &&
        !['like_count','comments_count'].includes(key)).map(key => [key, profile[key]]));
      const heading = document.createElement('h3');
      heading.textContent = '@' + profile.username;
      find('[data-ig-profile]').prepend(heading);
      fillPosts();
    };
    const displayDraft = result => {
      draft = result;
      const card = find('[data-ig-draft]');
      card.hidden = !result;
      find('[data-ig-approval]').hidden = !result || ['published','error','expired'].includes(result.phase);
      if (!result) return;
      const phase = {prepared:'Qoralama tayyorlandi', published:'E’lon qilindi', uncertain:'Meta tasdig‘i kutilmoqda',
        expired:'Qoralama muddati tugadi', error:'Meta mediani rad etdi'}[result.phase] || result.phase;
      card.textContent = '@' + result.username + ' · ' + kinds[result.kind] + '\n' + result.label +
        (result.caption ? '\n' + result.caption : '') + '\n' + phase +
        (result.meta_status ? ' · ' + result.meta_status : '');
      if (result.permalink && /^https:\/\/(www\.)?instagram\.com\//i.test(result.permalink)) {
        const link = document.createElement('button');
        link.type = 'button';
        link.className = 'setup-link';
        link.dataset.url = result.permalink;
        link.textContent = 'Instagram’dagi nashrni ochish';
        card.append(document.createElement('br'), link);
      }
      find('[data-ig-action=publish]').disabled = result.phase !== 'prepared';
      find('[data-ig-action=discard]').disabled = result.phase === 'uncertain';
    };
    const displayRule = rule => {
      const lastCheck = rule?.last_check ? '\nOxirgi tekshiruv · ' + new Date(rule.last_check * 1000).toLocaleString('uz') : '';
      show('[data-ig-rule]', !rule?.enabled ? 'Avtojavob o‘chiq.' :
        'Avtojavob yoqilgan · «' + rule.keyword + '» · ' + rule.sent + ' ta javob' + lastCheck +
        (rule.error ? '\n' + rule.error : ''));
    };
    const displayVideo = () => {
      show('[data-ig-publish-file]', publishFile ? 'Tanlangan video · ' + publishFile.name : '');
      show('[data-ig-source]', source?.name || '');
      show('[data-ig-export]', output?.name || '');
      find('[data-ig-export-actions]').hidden = !output;
    };
    const displayComments = () => {
      find('[data-ig-comments]').innerHTML = comments.length ? comments.map(row =>
        '<article class="instagram-comment" data-comment="' + esc(row.id) + '"><strong>' +
        esc(row.from?.username ? '@' + row.from.username : 'Izoh muallifi') + '</strong><p>' + esc(row.text) +
        '</p><details><summary>Javob va nazorat' + (row.hidden ? ' · Yashirilgan' : '') +
        '</summary><label>Javob <textarea rows="2" maxlength="1000"></textarea></label>' +
        button('Javobni yuborish', 'reply') + button('Javoblarni ko‘rish', 'replies') +
        button(row.hidden ? 'Ko‘rsatish' : 'Yashirish', 'hide') + '<div data-ig-replies></div>' +
        '<details><summary>Izohni o‘chirish</summary><p>Instagram bu izohni postdan olib tashlaydi.</p>' +
        button('O‘chirishni tasdiqlash', 'delete') + '</details></details></article>'
      ).join('') : '<p>Ko‘rsatiladigan izohlar yo‘q.</p>';
      find('[data-ig-action=more-comments]').hidden = !commentCursor;
    };
    const loadComments = async (more = false) => {
      const result = await api('comments', {media: selected(), cursor: more ? commentCursor : null});
      comments = more ? [...comments, ...result.items.filter(row => !comments.some(old => old.id === row.id))] : result.items;
      commentCursor = result.next;
      displayComments();
    };
    input('comment-media').addEventListener('change', () => {
      comments = []; commentCursor = null;
      find('[data-ig-comments]').replaceChildren();
      find('[data-ig-action=more-comments]').hidden = true;
    });
    root.addEventListener('click', async event => {
      const target = event.target.closest('[data-ig-action]');
      if (!target) return;
      const action = target.dataset.igAction;
      if (action === 'login-cancel') {
        try {
          const result = await api(action);
          if (result.cancelled) status('Instagram ulanishi bekor qilindi.');
        } catch (error) { status(error.message, true); }
        return;
      }
      if (busy) return;
      if (action === 'reconnect') {
        loginPanel.hidden = !loginPanel.hidden;
        if (!loginPanel.hidden) loginButton.focus();
        return;
      }
      if (action === 'tab') { changeTab(target.dataset.tab); return; }
      const row = target.closest('[data-comment]');
      const comment = row?.dataset.comment;
      busy = true;
      target.setAttribute('aria-busy', 'true');
      status('Bajarilmoqda…');
      try {
        let message = '';
        switch (action) {
        case 'login':
        case 'connect': {
          if (action === 'login') {
            loginButton.disabled = true;
            cancelButton.hidden = false;
            status('Brauzerda hisobingizni tanlang va ruxsat bering. A01 ulanishni kutyapti.');
          }
          const result = await api(action, action === 'login' ? {switch_account: Boolean(profile)} :
            {key:value('token'), login:value('login'), ...(value('login') === 'facebook' && {account:value('account')})});
          if (result.cancelled) {
            status('Instagram ulanishi bekor qilindi.');
            return;
          }
          input('token').value = '';
          input('account').value = '';
          comments = []; commentCursor = null; displayComments();
          find('[data-ig-insights]').replaceChildren();
          await loadProfile();
          const saved = await api('state');
          displayDraft(saved.draft); displayRule(saved.rule);
          message = 'Instagram hisobi ulandi.';
          break;
        }
        case 'disconnect':
          await api('disconnect');
          profile = null;
          posts = []; comments = []; postCursor = commentCursor = null;
          find('[data-ig-profile]').replaceChildren();
          find('[data-ig-insights]').replaceChildren();
          find('[data-ig-disconnect]').hidden = true;
          loginPanel.hidden = false;
          reconnectButton.hidden = true;
          find('[data-ig-profile-actions]').hidden = true;
          fillPosts(); displayDraft(null); displayRule(null); displayComments();
          message = 'Instagram hisobi uzildi.';
          break;
        case 'profile': await loadProfile(); break;
        case 'more-posts': await loadProfile(true); break;
        case 'insights':
        case 'post-insights': {
          const media = action === 'post-insights' ? value('insights-media') : null;
          if (action === 'post-insights' && !media) throw new Error('Post tanlang.');
          const report = await api('insights', {media});
          counts('[data-ig-insights]', report.map(metric => [metric.name,
            metric.total_value?.value ?? metric.values?.at(-1)?.value]));
          message = report.length ? 'Meta qaytargan ko‘rsatkichlar yangilandi.' : 'Meta ko‘rsatkich qaytarmadi.';
          break;
        }
        case 'comments': await loadComments(); break;
        case 'more-comments': await loadComments(true); break;
        case 'comments-off':
        case 'comments-on':
          await api('comments-toggle', {media:selected(), enabled:action === 'comments-on'});
          message = action === 'comments-on' ? 'Izoh yozish ochildi.' : 'Izoh yozish yopildi.';
          break;
        case 'replies': {
          const result = await api('replies', {media:selected(), comment});
          row.querySelector('[data-ig-replies]').textContent = result.items.map(reply =>
            ((reply.from?.username || '') + ' · ' + reply.text)).join('\n') || 'Javoblar yo‘q.';
          break;
        }
        case 'reply': {
          const field = row.querySelector('textarea');
          const result = await api('reply', {media:selected(), comment, text:field.value});
          if (result.status === 'sent') field.value = '';
          message = result.status === 'sent' ? 'Javob yuborildi.' : 'Bu izoh bo‘yicha javob qayd etilgan. Meta’dagi javoblarni tekshiring.';
          break;
        }
        case 'hide': {
          const entry = comments.find(item => String(item.id) === comment);
          await api('hide', {media:selected(), comment, hidden:!entry.hidden});
          entry.hidden = !entry.hidden;
          displayComments();
          break;
        }
        case 'delete':
          await api('delete', {media:selected(), comment, confirmed:true});
          comments = comments.filter(item => String(item.id) !== comment);
          displayComments();
          message = 'Izoh o‘chirildi.';
          break;
        case 'rule':
          displayRule(await api('rule', {media:selected(), keyword:value('keyword'), reply:value('reply')}));
          message = 'Avtojavob yangi izohlar uchun yoqildi.';
          break;
        case 'stop-rule': displayRule(await api('stop-rule')); break;
        case 'choose-publish': {
          const chosen = await api('choose');
          if (chosen.file) { publishFile = chosen; if (!['reel','story-video'].includes(value('kind'))) input('kind').value = 'reel'; }
          displayVideo();
          break;
        }
        case 'clear-video': publishFile = null; displayVideo(); break;
        case 'prepare':
          displayDraft(await api('prepare', {kind:value('kind'), url:value('url'), caption:value('caption'),
            alt:value('alt'), file:publishFile?.file}));
          message = 'Qoralamani ko‘rib chiqing va e’lonni tasdiqlang.';
          break;
        case 'check-draft':
        case 'publish':
          displayDraft(await api('finish', {container:draft.container, publish:action === 'publish'}));
          message = draft.phase === 'published' ? 'Instagram’da e’lon qilindi.' : '';
          break;
        case 'discard': await api('discard'); displayDraft(null); break;
        case 'choose-edit': {
          const chosen = await api('choose');
          if (chosen.file) { source = chosen; output = null; }
          displayVideo();
          break;
        }
        case 'render':
          output = await api('render', {file:source?.file, start:value('start'), end:value('end'),
            framing:value('framing'), mute:input('mute').checked});
          displayVideo();
          message = 'MP4 tayyor.';
          break;
        case 'open-file': await api('open-file', {file:output.file}); break;
        case 'use-export':
          publishFile = output;
          input('kind').value = 'reel';
          displayVideo();
          changeTab('publish');
          message = 'Eksport Reel qoralamasiga tanlandi.';
          break;
        case 'plan': {
          const result = await api('plan', {brief:value('brief'), mode:value('mode'), profile:input('include-profile').checked});
          show('[data-ig-plan]', result.text);
          break;
        }
        }
        status(message);
      } catch (error) {
        status(error.message, true);
      } finally {
        busy = false;
        loginButton.disabled = false;
        cancelButton.hidden = true;
        target.removeAttribute('aria-busy');
      }
    });
    api('state').then(result => { displayDraft(result.draft); displayRule(result.rule); }).catch(error => status(error.message, true));
    const poll = setInterval(() => {
      if (!root.isConnected) { clearInterval(poll); return; }
      if (!busy && !find('[data-ig-panel=comments]').hidden) {
        api('state').then(result => displayRule(result.rule)).catch(() => {});
      }
    }, 15000);
    if (connected) loadProfile().catch(error => { loginPanel.hidden = false; status(error.message, true); });
  }
  return {markup, mount};
})();
