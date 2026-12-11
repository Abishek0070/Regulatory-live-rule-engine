import {test} from 'node:test'
import assert from 'node:assert/strict'
import {createServer} from '../frontend/node_modules/vite/dist/node/index.js'
import React from '../frontend/node_modules/react/index.js'
import {renderToStaticMarkup} from '../frontend/node_modules/react-dom/server.node.js'

test('synthetic timeline renders offline with stages, retry and evidence', async () => {
  const server = await createServer({root: 'frontend', optimizeDeps: {noDiscovery: true},
    server: {middlewareMode: true}})
  try {
    const {default: Traceability, demoEvents, demoLogs, demoWorkflow} = await server.ssrLoadModule('/src/traceability.jsx')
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
    assert.match(html, /role="tab"[^>]*>Logs/)
    const logsHtml = renderToStaticMarkup(React.createElement(Traceability, {
      events: demoEvents, logs: demoLogs, workflowId: demoWorkflow, demo: true, initialTab: 'logs',
    }))
    assert.match(logsHtml, /Structured logs/)
    assert.match(logsHtml, /Log level filter/)
    assert.match(logsHtml, /Sanitized error/)
    assert.match(logsHtml, /OperationalError/)
    assert.match(logsHtml, /DEBUG/)
    assert.match(logsHtml, /ERROR/)
    const {readWorkflowResponse} = await server.ssrLoadModule('/src/main.jsx')
    await assert.rejects(readWorkflowResponse(new Response('', {status: 500,
      headers: {'content-type': 'text/plain'}})), /Workflow service returned HTTP 500/)
  } finally {
    await server.close()
  }
})
