import assert from 'node:assert/strict'

import { capabilityForChatRoute, routeForCapability, routesForRoutingMetadata } from '../src/lib/aiChatRouting'

assert.equal(capabilityForChatRoute('auto'), undefined)
assert.equal(capabilityForChatRoute('r2'), 'document_explanation')
assert.equal(routeForCapability('stable_education'), 'R1')
assert.equal(routeForCapability('document_explanation'), 'R2')
assert.equal(routeForCapability('directional_outlook'), 'R4')
assert.equal(routeForCapability('unknown'), null)
assert.deepEqual(routesForRoutingMetadata({ selected_routes: ['R1', 'R2'] }), ['R1', 'R2'])
assert.deepEqual(routesForRoutingMetadata({ selected_routes: ['R2', 'R2', 'R1'] }), ['R2', 'R1'])
assert.deepEqual(routesForRoutingMetadata(undefined), [])

console.log('aiChat automatic routing tests passed')
