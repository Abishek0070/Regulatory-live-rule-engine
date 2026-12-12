import {test} from 'node:test'
import assert from 'node:assert/strict'
import {createServer} from '../frontend/node_modules/vite/dist/node/index.js'
import React from '../frontend/node_modules/react/index.js'
import {renderToStaticMarkup} from '../frontend/node_modules/react-dom/server.node.js'

test('synthetic agent trace and structured logs render offline', async () => {
  const server = await createServer({root: 'frontend', optimizeDeps: {noDiscovery: true},
    server: {middlewareMode: true}})
  try {
    const {default: Traceability, buildAgentGroups, discoverAgents, demoEvents, demoLogs, demoWorkflow} =
      await server.ssrLoadModule('/src/traceability.jsx')
    const html = renderToStaticMarkup(React.createElement(Traceability, {
      events: demoEvents, workflowId: demoWorkflow, demo: true,
    }))
    assert.match(html, /Synthetic demo mode/)
    assert.match(html, /Agents in workflow order/)
    assert.match(html, /Overall<\/span><strong>success/)
    assert.match(html, /1 failure\(s\), 1 retry event\(s\); recovered/)
    assert.equal((html.match(/class="trace-stage-toggle"/g) || []).length, 3)
    assert.equal((html.match(/aria-expanded="false"/g) || []).length, 3)
    const failedEvents = [
      ...demoEvents.slice(0, 12),
      {...demoEvents[12], status: 'failed'},
    ]
    const failedHtml = renderToStaticMarkup(React.createElement(Traceability, {
      events: failedEvents, workflowId: demoWorkflow,
    }))
    assert.match(failedHtml, /aria-expanded="true"/)
    assert.match(failedHtml, /bank retrieval retry/)
    assert.match(failedHtml, /bank retrieval failed/)
    assert.match(failedHtml, /obligation classified full/)
    assert.match(failedHtml, /clause:POLICY:v1:control-7/)
    const futureEvents = [...demoEvents.slice(0, 2),
      {...demoEvents[2], id: 99, agent: 'Agent3', event: 'screening_failed', status: 'failed'},
      {...demoEvents[3], id: 100, agent: 'Agent4', event: 'review_pending', status: 'review'}]
    assert.deepEqual(discoverAgents(futureEvents), ['Orchestrator', 'RIA', 'Agent3', 'Agent4'])
    assert.equal(buildAgentGroups(futureEvents).groups.find(group => group.name === 'Agent3').status, 'failed')
    const futureHtml = renderToStaticMarkup(React.createElement(Traceability, {
      events: futureEvents, workflowId: demoWorkflow,
    }))
    assert.match(futureHtml, /<option value="Agent3">Agent3<\/option>/)
    assert.match(futureHtml, /<option value="Agent4">Agent4<\/option>/)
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
