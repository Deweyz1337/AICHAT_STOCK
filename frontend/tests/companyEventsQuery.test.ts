import assert from 'node:assert/strict';
import { companyEventsQueryString } from '../src/lib/hooks/useCompanyEvents';

const query = companyEventsQueryString({
    limit: 50,
    language: 'cn',
    types: ['agm', 'egm'],
    priceAdjusting: true,
});

const params = new URLSearchParams(query);
assert.equal(params.get('limit'), '50');
assert.equal(params.get('lang'), 'cn');
assert.equal(params.get('types'), 'agm,egm');
assert.equal(params.get('price_adjusting'), 'true');

console.log('company events query behavior ok');
