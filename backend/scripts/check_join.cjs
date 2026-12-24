// Execute the actual inline scripts with a minimal DOM and real loopback HTTP.
const lines = require('node:readline').createInterface({input:process.stdin});
const input = lines[Symbol.asyncIterator]();
const vm = require('node:vm');
const assert = require('node:assert/strict');
let origin, mode, url, profile, plan;
let next, attempts = 0, writes = 0, dropped = false, offline = false;
async function local(path, options) {
    const dest = new URL(path, origin);
    assert.equal(dest.origin, origin);
    if (offline && dest.pathname.endsWith('/me/progress')) throw Error('offline');
    if (dest.pathname.endsWith('/accept')) {
        assert.equal(dest.pathname, '/api/betting-plans/' + plan + '/accept');
        attempts++;
    }
    const result = await fetch(dest, {...options, headers:{Origin: origin, ...options?.headers}, redirect:'error'});
    if (mode.startsWith('lost-') && options?.method === 'POST' &&
        (dest.pathname.endsWith('/' + mode.slice(5)) ||
        (mode === 'lost-create' && dest.pathname === '/api/betting-plans'))) {
        writes++;
        assert.equal(result.status, mode === 'lost-create' ? 201 : 200);
        await result.text();
        dropped = true;
        offline = !['lost-accept','lost-create'].includes(mode);
        throw Error('response lost');
    }
    if (dest.pathname === '/api/invitations/join-options') {
        assert.match(result.headers.get('cache-control'), /no-store/);
        const data = await result.clone().json();
        assert.equal(data.invitations.length, mode === 'choose' ? 2 : 1);
        assert.doesNotMatch(JSON.stringify(data), /weight|email|invite_token/);
    }
    return result;
}
async function page(path) {
    const response = await local(path);
    assert.equal(response.status, 200);
    const html = await response.text();
    const elements = {};
    for (const [tag, id] of html.matchAll(/<[^>]+\sid=['"]([\w-]+)['"][^>]*>/g)) {
        elements[id] = {
            hidden: tag.includes(' hidden'), fields: {}, options: [],
            addEventListener(name, fn) { this[name] = fn; },
            replaceChildren(...options) { this.options = options; },
            add(option, index = this.options.length) { this.options.splice(index, 0, option); },
            reset() { this.fields = {}; },
        };
    }
    const ref = html.match(/name='referral_code' value='([^']*)'/)?.[1];
    const context = vm.createContext({
        window: {confirm:() => true}, fetch: local, URL, URLSearchParams, AbortSignal, crypto: require('node:crypto'),
        sessionStorage: {getItem() { throw Error('storage disabled'); }},
        history: {replaceState() {}},
        location: {search: new URL(path, origin).search, replace(value) { next = value; }},
        document: {getElementById: id => elements[id], querySelector: () => ({value:ref})},
        Option: class { constructor(text, value) { Object.assign(this, {text, value}); }},
        FormData: class {
            constructor(form) { this.fields = form.fields; }
            entries() { return Object.entries(this.fields); }
            get(key) { return this.fields[key]; }
        },
    });
    for (const [, script] of html.matchAll(/<script>([\s\S]*?)<\/script>/g)) {
        vm.runInContext(script, context, {timeout:1000});
    }
    return {elements, ref};
}
async function check() {
    ({origin, mode, url, profile, plan} = JSON.parse((await input.next()).value));
    assert.match(origin, /^http:\/\/127\.0\.0\.1:\d+$/);
    const event = {preventDefault() {}};
    if (mode === 'lost-create') {
        const {elements:e} = await page(url);
        const form = e['plan-form'];
        for (let i=0; i<250 && form.hidden; i++) await new Promise(resolve => setTimeout(resolve,10));
        assert.ok(!form.hidden);
        const day = n => new Date(Date.now()+n*86400000).toISOString().slice(0,10);
        form.fields = {invitee_email:'guest@example.com',bet_amount:7.25,initial_weight:80,
            target_weight:79,start_date:day(1),end_date:day(12)};
        await Promise.all([form.submit(event),form.submit(event)]);
        assert.ok(form.hidden && dropped && writes === 1);
        assert.match(e.status.textContent,/避免重复创建/);
        assert.ok(!e.plans.hidden && e.leave.hidden && e.approve.hidden);
        const match = e.plans.options.find(option => option.text.includes('等待加入'));
        e.plans.value = match.value;
        e.plans.change();
        assert.match(e['progress-funds'].textContent, /已冻结/);
        assert.match(e.leave.textContent,/撤销/);
        return;
    }
    if (['lost-doublecheck', 'lost-confirm', 'lost-reject'].includes(mode)) {
        const {elements:e} = await page('/register?progress=1');
        const login = e['login-form'];
        login.fields = {email:profile.email, password:profile.password};
        await login.submit(event);
        const detail = e['progress-detail'];
        assert.ok(detail.textContent?.includes(plan.slice(-6)), e['progress-message'].textContent);
        assert.equal(e.approve.hidden, mode === 'lost-reject');
        assert.match(e['progress-funds'].textContent, /冻结/);
        const button = mode === 'lost-confirm' ? e.approve : e.leave;
        await Promise.all([button.click(), button.click()]);
        assert.ok(dropped);
        assert.match(e['progress-message'].textContent, /暂时无法确认/);
        assert.ok(e.leave.hidden && e.approve.hidden && e['progress-funds'].hidden);
        offline = false;
        await e['refresh-plan'].click();
        assert.match(detail.textContent, mode === 'lost-confirm' ? /已生效/ :
            mode === 'lost-reject' ? /已拒绝/ : /已取消/);
        assert.match(e['progress-funds'].textContent, mode === 'lost-confirm' ? /冻结/ : /已解冻/);
        assert.equal(writes, 1);
        return;
    }
    if (mode !== 'choose') {
        const landing = await local(url);
        assert.equal(landing.status, 200);
        const register = (await landing.text()).match(/href='(\/register[^']+)'/)[1];
        const {elements, ref} = await page(register);
        const form = elements[mode === 'register' ? 'register-form' : 'login-form'];
        form.fields = mode !== 'register' ? {email:profile.email, password:profile.password} :
            {...profile, referral_code:ref};
        await form.submit(event);
        assert.ok(next?.startsWith('/accept-invite?handoff='), elements.status.textContent);
    }
    const {elements:e} = await page(next || url);
    for (let i=0; i<250 && e.summary.textContent.includes('正在'); i++) {
        await new Promise(resolve => setTimeout(resolve, 10));
    }
    const form = e['accept-form'];
    if (mode === 'lost-accept') {
        form.fields = {initial_weight:79, target_weight:78};
        await form.submit(event);
        assert.ok(dropped && writes === 1 && form.hidden);
        assert.match(e['progress-detail'].textContent, /等待好友确认/);
        assert.match(e['progress-funds'].textContent, /已冻结/);
        assert.equal(e.leave.hidden, false);
    } else if (mode === 'choose') {
        assert.ok(form.hidden && !e.chooser.hidden);
        assert.equal(e.choices.options.length, 3);
        e.choices.value = e.choices.options[1].value;
        e.choices.change();
        assert.ok(!form.hidden);
    } else if (mode === 'register') {
        assert.ok(form.hidden && !e.retry.hidden, e.status.textContent);
        assert.match(e.funds.textContent, /还差 5\.50 元/);
        console.log('shortfall');
        assert.equal((await input.next()).value, 'refresh');
        await e.retry.click();
        assert.ok(!form.hidden && e.retry.hidden);
        assert.match(e.funds.textContent, /冻结后可用 4\.00 元/);
        form.fields = {initial_weight:79, target_weight:78};
        await form.submit(event);
        assert.equal(attempts, 1);
        assert.match(e.status.textContent, /等待好友确认/);
    } else {
        assert.ok(!form.hidden && e.chooser.hidden, e.status.textContent);
        assert.match(e.funds.textContent, /冻结后可用 92\.75 元/);
        form.fields = {initial_weight:76, target_weight:77};
        await form.submit(event);
        assert.equal(attempts, 0);
        assert.match(e.status.textContent, /低于当前/);
        form.fields.target_weight = 75;
        await Promise.all([form.submit(event), form.submit(event)]);
        assert.equal(attempts, 1);
        assert.match(e.status.textContent, /等待好友确认/);
    }
}
check().catch(error => { console.error(error); process.exitCode = 1; })
    .finally(() => { lines.close(); process.stdin.unref(); });
