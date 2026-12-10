import { catalog, productById } from './catalog.js';

const currency = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' });
const iconBag = '<svg class="icon" viewBox="0 0 24 24"><path d="M5 7h14l2 14H3L5 7Z M8 8V6a4 4 0 0 1 8 0v2"/></svg>';
const iconZoom = '<svg class="icon" viewBox="0 0 24 24"><circle cx="10" cy="10" r="6"/><path d="m15 15 5 5M7 10h6m-3-3v6"/></svg>';

export function escapeHtml(value) {
    return String(value ?? '').replace(/[&<>"']/g, char => ({
        '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
    })[char]);
}

function availability(stock) {
    const label = stock == null ? 'Availability unknown' : stock <= 0 ? 'Sold out' :
        stock === 1 ? 'Only 1 left' : stock + ' in stock';
    const style = stock == null || stock <= 0 ? 'empty' : stock === 1 ? 'low' : '';
    return '<p class="availability ' + style + '"><span class="dot"></span>' + escapeHtml(label) + '</p>';
}

function productLink(p) {
    return '#product/' + encodeURIComponent(p.id);
}

function card(p, item) {
    return `<article class="card" data-product="${p.id}">
        <a class="card-photo" href="${productLink(p)}"><img src="${p.image}" alt="${p.name}">
            ${item?.stock === 1 ? '<span class="tag">LAST UNIT</span>' : ''}
        </a>
        <div class="card-copy">
            <p class="category">${p.category}</p>
            <h3><a href="${productLink(p)}">${p.name}</a></h3>
            <div class="card-bottom">
                <div><p class="card-price">${currency.format(p.price)}</p>${availability(item?.stock)}</div>
                <a class="card-arrow" href="${productLink(p)}" aria-label="View ${p.name}"><svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="m9 6 6 6-6 6"/></svg></a>
            </div>
        </div>
    </article>`;
}

export function shopView(products) {
    const featured = catalog[0];
    const items = new Map(products.map(item => [item.productId, item]));
    return `<section class="hero">
        <div class="hero-copy"><p class="eyebrow">Black Friday / 2026</p>
            <h1>Good tech.<br>Better prices.</h1>
            <p>Everyday essentials, selected for the season. Limited stock. Find your next favorite.</p>
            <a class="btn" href="#deals">Explore the drop <span aria-hidden="true">→</span></a>
        </div>
        <a class="hero-image" href="${productLink(featured)}" aria-label="View Studio Wireless Headphones">
            <img src="${featured.image}" alt="Black over-ear headphones"><span class="tag">FEATURED / AUDIO</span>
        </a>
    </section>
    <section id="deals"><div class="section-head">
        <div><h2>Black Friday deals. <span>Made for every day.</span></h2></div>
        <p>4 selected products</p>
    </div><div class="grid">${catalog.map(p => card(p, items.get(p.id))).join('')}</div>
    <p class="catalog-foot">Prices are illustrative. Availability is read from the lab database.</p></section>`;
}

export function detailView(p, item, notice, busy) {
    const stock = item?.stock;
    return `<div class="crumb"><a href="#shop">Shop</a><span>/</span><span>${p.category}</span><span>/</span><span>${p.name}</span></div>
    <section class="product">
        <div class="gallery" data-product="${p.id}"><img src="${p.image}" alt="${p.name}"><span class="tag">BLACK FRIDAY</span>
            <button class="zoom" id="zoom" aria-label="Enlarge product image">${iconZoom}</button>
        </div>
        <div class="info"><p class="eyebrow">The limited drop / ${p.category}</p>
            <h1>${p.name}</h1><p class="sub">${p.description}</p>
            <p class="price">${currency.format(p.price)}</p><p class="note">Illustrative price · No payment required</p>
            <div class="line"></div><strong>Color:</strong> <span class="note">${p.color}</span><div class="swatch"></div>
            ${availability(stock)}
            <p class="note">Available quantity: ${escapeHtml(stock ?? 'Unknown')} · One unit per purchase.</p>
            <button class="btn buy" id="buy" ${busy || stock == null || stock <= 0 ? 'disabled' : ''}>
                ${iconBag} ${busy ? 'Processing purchase…' : stock == null ? 'Availability unknown' : stock <= 0 ? 'Sold out' : 'Buy now'}
            </button>
            <button class="refresh" id="refresh" ${busy ? 'disabled' : ''}>↻ Refresh availability</button>
            <div class="notice ${notice?.type === 'error' ? 'error' : ''}" role="status" id="feedback">${escapeHtml(notice?.text)}</div>
            <p class="note">Demonstration store. Orders are persisted in the lab database; no payment or personal information is required.</p>
        </div>
    </section>
    <section class="details"><div><h2>Designed for everyday use.</h2><p>${p.description}</p></div>
        <div><h2>Product highlights</h2><ul>${p.features.map(f => '<li>' + f + '</li>').join('')}</ul></div>
    </section>`;
}

export function orderList(list) {
    return list.length ? [...list].sort((a, b) => Date.parse(b.createdAt) - Date.parse(a.createdAt)).map(o => `
        <div class="order"><div><div class="order-name">${escapeHtml(productById(o.productId)?.name ?? o.productId)}</div>
        <span class="note">Order ${escapeHtml(o.orderId)} · 1 unit</span></div>
        <time datetime="${escapeHtml(o.createdAt)}">${escapeHtml(new Date(o.createdAt).toLocaleString('en-US'))}</time>
        <span class="state">✓ Confirmed</span></div>`).join('') : '<p class="note">No confirmed orders yet.</p>';
}

export function ordersView(orders) {
    return `<div class="crumb"><a href="#shop">Shop</a> / Orders</div>
    <section class="panel"><h1>Confirmed orders</h1><p class="note">All persisted orders in this shared lab (not a personal purchase history).</p>
    <button class="btn secondary" id="refresh">↻ Refresh orders</button>
    ${orderList(orders)}<a href="#shop" class="btn secondary" style="margin-top:20px">Continue shopping</a></section>`;
}

export function labView({ product, orders, strategy, selectedId, baseline, result, busy }) {
    const list = orders.filter(o => o.productId === selectedId);
    const metric = (label, value) => '<div class="metric"><small>' + label + '</small><b>' + escapeHtml(value) + '</b></div>';
    const resultView = result ? `<div class="result ${result.invalid ? 'neutral' : result.ok ? '' : 'bad'}">
        <strong>${escapeHtml(result.title)}</strong>${escapeHtml(result.message)}</div>` :
        '<div class="result neutral">No consistency verdict yet. Capture a baseline before the run and evaluate after all purchase attempts have completed.</div>';
    return `<div class="crumb"><a href="#shop">Shop</a> / Experiment monitor</div>
    <section class="panel"><div class="panel-top"><div><p class="eyebrow">Developer view / Live data</p><h1>Experiment monitor</h1>
        <p class="note">Strategy on this server: <strong>${escapeHtml(strategy)}</strong></p></div>
        <div class="controls"><label for="labProduct">Product</label><select id="labProduct">
        ${catalog.map(p => '<option value="' + p.id + '" ' + (p.id === selectedId ? 'selected' : '') + '>' + p.name + '</option>').join('')}
        </select></div></div>
        <p class="note">Use a dedicated dataset. Stock and orders are separate reads, not an atomic snapshot. Only capture or evaluate while all writers are idle. No reset is performed here.</p>
        <div class="controls"><button id="refresh" ${busy ? 'disabled' : ''}>Refresh data</button>
        <button id="capture" ${busy ? 'disabled' : ''}>Capture baseline (before run)</button>
        <button id="evaluate" ${!baseline || busy ? 'disabled' : ''}>Evaluate completed run</button></div>
        <div class="metrics">${metric('Initial stock', baseline?.stock ?? '—')}${metric('Current stock', product.stock)}${metric('New orders', baseline ? list.filter(o => !baseline.orderIds.has(o.orderId)).length : '—')}</div>
        ${baseline ? '<p class="note">Baseline captured ' + escapeHtml(baseline.time) + ' · ' + baseline.orderIds.size + ' existing orders. Kept in this tab until reload.</p>' : ''}
        ${resultView}<h2>Confirmed orders for this product (${list.length})</h2>${orderList(list)}
    </section>`;
}

export function errorView(message) {
    return `<section class="panel"><h1>Unable to load this page</h1><p role="alert">${escapeHtml(message)}</p>
        <button class="btn" id="refresh">Try again</button> <a href="#shop" class="btn secondary">Back to shop</a></section>`;
}
