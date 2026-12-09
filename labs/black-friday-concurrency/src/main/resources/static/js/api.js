export class ApiError extends Error {
    constructor(status, code, message) {
        super(message);
        this.status = status;
        this.code = code;
    }
}

async function request(path, options = {}) {
    const response = await fetch(path, {
        cache: 'no-store',
        ...options,
        headers: { Accept: 'application/json', ...options.headers }
    });
    const body = await response.json();
    if (!response.ok) {
        throw new ApiError(response.status, body.code, body.message || 'Request failed.');
    }
    return body;
}

export const api = {
    products: () => request('/api/products'),
    product: id => request('/api/products/' + encodeURIComponent(id)),
    orders: () => request('/api/orders'),
    labInfo: () => request('/api/lab/info'),
    purchase: productId => request('/api/orders', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ productId })
    })
};
