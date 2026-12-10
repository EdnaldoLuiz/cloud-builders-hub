// Capture and compare only after the operator has stopped all writes.
export function captureBaseline(product, orders) {
    return {
        stock: product.stock,
        orderIds: new Set(orders.filter(o => o.productId === product.productId).map(o => o.orderId)),
        time: new Date().toISOString()
    };
}

export function evaluateRun(baseline, product, orders) {
    const ids = new Set(orders.filter(o => o.productId === product.productId).map(o => o.orderId));
    if ([...baseline.orderIds].some(id => !ids.has(id))) {
        return { invalid: true, title: 'Baseline no longer valid',
            message: 'Previously existing orders disappeared. Capture a new baseline before another run.' };
    }
    const count = [...ids].filter(id => !baseline.orderIds.has(id)).length;
    const equal = product.stock + count === baseline.stock;
    const ok = product.stock >= 0 && count <= baseline.stock && equal;
    return {
        ok,
        title: product.stock + ' + ' + count + (equal ? ' = ' : ' ≠ ') + baseline.stock,
        message: (ok ? 'Observed invariants hold.' : 'Observed inventory inconsistency.') +
            ' Valid only for a settled run without replenishment, resets or concurrent writes.'
    };
}
