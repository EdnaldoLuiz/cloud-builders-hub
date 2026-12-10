import { api, ApiError } from './api.js';
import { productById } from './catalog.js';
import { shopView, detailView, ordersView, labView, errorView } from './views.js';
import { captureBaseline, evaluateRun } from './experiment.js';

const main = document.querySelector('#main');
const count = document.querySelector('#orderCount');
const baselines = new Map();
let selectedId = 'headphone-001';
let generation = 0;
let purchaseBusy = false;
let notice = null;
let ordersOrigin = null;
let pendingRestore = null;
const ordersLink = document.querySelector('.bag');

// Browser history navigation and the Orders toggle share the same route handler.
// Restore after the asynchronous view has rendered, not while it is loading.
history.scrollRestoration = 'manual';

const path = () => location.hash.slice(1) || 'shop';
const bind = (id, callback) => {
    const element = document.getElementById(id);
    if (element) element.onclick = callback;
};

async function updateCount(token) {
    try {
        const orders = await api.orders();
        if (token === generation) count.textContent = orders.length;
    } catch {
        if (token === generation) count.textContent = '—';
    }
}

function purchaseMessage(error) {
    if (error instanceof ApiError && [400, 404, 409].includes(error.status)) {
        return error.message;
    }
    return 'Purchase outcome is unknown. Refresh stock and orders before attempting another purchase. No automatic retry was made.';
}

async function buy(p, item) {
    if (purchaseBusy || item?.stock == null || item.stock <= 0) return;
    purchaseBusy = true;
    notice = null;
    renderDetail(p, item);
    try {
        const order = await api.purchase(p.id);
        notice = { id: p.id, type: 'success', text: 'Order confirmed! Reference: ' + order.orderId };
    } catch (error) {
        notice = { id: p.id, type: 'error', text: purchaseMessage(error) };
    } finally {
        purchaseBusy = false;
        await route({ preserveScroll: true });
    }
}

function renderDetail(p, item) {
    main.innerHTML = detailView(p, item, notice?.id === p.id ? notice : null, purchaseBusy);
    bind('buy', () => buy(p, item));
    bind('refresh', () => route({ preserveScroll: true }));
    bind('zoom', () => {
        const image = document.getElementById('zoomImage');
        image.src = p.image;
        image.alt = p.name;
        document.getElementById('zoomDialog').showModal();
    });
}

async function renderLab(token, action) {
    const id = selectedId;
    const [product, orders, info] = await Promise.all([api.product(id), api.orders(), api.labInfo()]);
    if (token !== generation) return;
    let baseline = baselines.get(id);
    let result = null;
    if (action === 'capture' && !purchaseBusy) {
        baseline = captureBaseline(product, orders);
        baselines.set(id, baseline);
    }
    if (action === 'evaluate' && baseline && !purchaseBusy) {
        result = evaluateRun(baseline, product, orders);
    }
    main.innerHTML = labView({ product, orders, strategy: info.strategy, selectedId: id, baseline, result, busy: purchaseBusy });
    count.textContent = orders.length;
    document.getElementById('labProduct').onchange = event => {
        selectedId = event.target.value;
        route({ preserveScroll: true });
    };
    bind('refresh', () => route({ preserveScroll: true }));
    bind('capture', () => route({ preserveScroll: true, action: 'capture' }));
    bind('evaluate', () => route({ preserveScroll: true, action: 'evaluate' }));
}

async function route({ preserveScroll = false, action } = {}) {
    const token = ++generation;
    const current = path();
    const scrollBeforeRender = window.scrollY;
    const restore = pendingRestore?.route === current ? pendingRestore : null;
    if (pendingRestore && !restore) pendingRestore = null;
    if (current !== 'orders' && !restore) ordersOrigin = null;
    updateNavigation(current);
    main.innerHTML = '<p role="status">Loading…</p>';
    updateCount(token);
    try {
        if (current.startsWith('product/')) {
            const p = productById(current.slice('product/'.length));
            if (!p) throw new Error('Product not found.');
            let item;
            try {
                item = await api.product(p.id);
            } catch (error) {
                if (token !== generation) return;
                if (notice?.id !== p.id) notice = { id: p.id, type: 'error', text: 'Availability could not be loaded. Refresh to try again.' };
                else if (notice.type === 'success' && !notice.text.includes('Availability')) notice.text += ' Availability could not be refreshed.';
            }
            if (token !== generation) return;
            renderDetail(p, item);
            document.title = p.name + ' — DROP.';
        } else if (current === 'orders') {
            const orders = await api.orders();
            if (token !== generation) return;
            main.innerHTML = ordersView(orders);
            count.textContent = orders.length;
            bind('refresh', () => route({ preserveScroll: true }));
            document.title = 'Orders — DROP.';
        } else if (current === 'lab') {
            await renderLab(token, action);
            if (token !== generation) return;
            document.title = 'Experiment monitor — DROP.';
        } else {
            const products = await api.products();
            if (token !== generation) return;
            main.innerHTML = shopView(products);
            document.title = 'DROP. — Black Friday';
        }
    } catch (error) {
        if (token !== generation) return;
        main.innerHTML = errorView(error instanceof ApiError ? error.message : 'Unable to retrieve data. Check that the lab server and database are running.');
        bind('refresh', () => route({ preserveScroll: true }));
    }
    if (token !== generation) return;
    // Wait for image geometry to settle before restoring a saved scroll position.
    if (restore || preserveScroll) {
        const images = [...main.querySelectorAll('img')];
        await Promise.allSettled(images.map(img => img.decode()));
        if (token !== generation) return;
        window.scrollTo(0, restore?.scroll ?? scrollBeforeRender);
        if (restore && pendingRestore === restore) pendingRestore = null;
    } else if (current === 'deals') {
        document.getElementById('deals')?.scrollIntoView();
    } else {
        window.scrollTo(0, 0);
    }
}

function updateNavigation(current) {
    const shop = document.getElementById('navShop');
    const deals = document.getElementById('navDeals');
    for (const link of [shop, deals, ordersLink]) link.removeAttribute('aria-current');
    if (current === 'orders') ordersLink.setAttribute('aria-current', 'page');
    else if (current === 'deals') deals.setAttribute('aria-current', 'location');
    else if (current === 'shop' || current.startsWith('product/')) shop.setAttribute('aria-current', 'page');
    ordersLink.setAttribute('aria-label', current === 'orders' ? 'Close orders and return' : 'Open orders');
}

ordersLink.addEventListener('click', event => {
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey || event.button !== 0) return;
    event.preventDefault();
    const current = path();
    if (current === 'orders') {
        pendingRestore = ordersOrigin ?? { route: 'shop', scroll: 0 };
        ordersOrigin = null;
        // Replace the Orders entry so closing it does not reopen it via Back.
        location.replace('#' + pendingRestore.route);
    } else {
        ordersOrigin = { route: current, scroll: window.scrollY };
        location.hash = 'orders';
    }
});

bind('closeZoom', () => document.getElementById('zoomDialog').close());
window.addEventListener('hashchange', () => route());
route();
