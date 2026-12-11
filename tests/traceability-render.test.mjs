import {test} from 'node:test'
import assert from 'node:assert/strict'
import {createServer} from '../frontend/node_modules/vite/dist/node/index.js'
import React from '../frontend/node_modules/react/index.js'
import {renderToStaticMarkup} from '../frontend/node_modules/react-dom/server.node.js'

test('synthetic timeline renders offline with stages, retry and evidence', async () => {
  const server = await createServer({root: 'frontend', optimizeDeps: {noDiscovery: true},
    server: {middlewareMode: true}})
  try {
    const {default: Traceability, demoEvents, demoWorkflow} = await server.ssrLoadModule('/src/traceability.jsx')
    const html = renderToStaticMarkup(React.createElement(Traceability, {
      events: demoEvents, workflowId: demoWorkflow, demo: true,
    }))
    assert.match(html, /Synthetic demo mode/)
    assert.match(html, /Workflow timeline/)
    assert.match(html, /bank retrieval retry/)
    assert.match(html, /bank retrieval failed/)
    assert.match(html, /obligation classified full/)
    assert.match(html, /clause:POLICY:v1:control-7/)
    assert.match(html, /Correlation ID search/)
  } finally {
    await server.close()
  }
})
