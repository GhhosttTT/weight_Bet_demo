// Execute the actual inline scripts with a minimal DOM and real loopback HTTP.
const lines = require('node:readline').createInterface({input:process.stdin});
const input = lines[Symbol.asyncIterator]();
const vm = require('node:vm');
const assert = require('node:assert/strict');
let origin, mode, url, profile, plan;
let next, attempts = 0;
async function local(path, options) {
    const dest = new URL(path, origin);
    assert.equal(dest.origin, origin);
    if (dest.pathname.endsWith('/accept')) {
        assert.equal(dest.pathname, '/api/betting-plans/' + plan + '/accept');
        attempts++;
    }
    const result = await fetch(dest, {...options, headers:{Origin: origin, ...options?.headers}, redirect:'error'});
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
            replaceChildren(option) { this.options = [option]; },
            add(option) { this.options.push(option); },
            reset() { this.fields = {}; },
        };
    }
    const ref = html.match(/name='referral_code' value='([^']*)'/)?.[1];
    const context = vm.createContext({
        window: {}, fetch: local, URL, URLSearchParams, crypto: require('node:crypto'),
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
    if (mode !== 'choose') {
        const landing = await local(url);
        assert.equal(landing.status, 200);
        const register = (await landing.text()).match(/href='(\/register[^']+)'/)[1];
        const {elements, ref} = await page(register);
        const form = elements[mode + '-form'];
        form.fields = mode === 'login' ? {email:profile.email, password:profile.password} :
            {...profile, referral_code:ref};
        await form.submit(event);
        assert.ok(next?.startsWith('/accept-invite?handoff='), elements.status.textContent);
    }
    const {elements:e} = await page(next || url);
    for (let i=0; i<250 && e.summary.textContent.includes('正在'); i++) {
        await new Promise(resolve => setTimeout(resolve, 10));
    }
    const form = e['accept-form'];
    if (mode === 'choose') {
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
