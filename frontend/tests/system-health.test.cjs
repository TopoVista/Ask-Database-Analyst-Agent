const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const ts = require('typescript');
const React = require('react');
const {renderToStaticMarkup} = require('react-dom/server');

const source = fs.readFileSync(path.join(__dirname, '../src/app/(dashboard)/system-health/page.tsx'), 'utf8');
const emitted = ts.transpileModule(source, {
  compilerOptions: {
    module: ts.ModuleKind.CommonJS,
    jsx: ts.JsxEmit.ReactJSX,
    target: ts.ScriptTarget.ES2022,
    esModuleInterop: true,
  },
}).outputText;

const workspaceData = {workspace_id: 'synthetic-workspace'};
const emptyQueue = {
  queue: {status_counts: {}, pending_count: 0, running_count: 0, failed_count: 0, oldest_pending_at: null},
  components: [], limitations: [],
};

function render({auth = {isLoaded: true, userId: 'synthetic-user'}, workspace = {data: workspaceData}, health = {}, audit = {}, deployment = {}} = {}) {
  const queries = {};
  const refreshes = [];
  let refreshButton;
  let tokenCalls = 0;
  let healthCalls = 0;
  let auditCalls = 0;
  const states = {'replay-workspace': workspace, 'system-health': health, 'deployment-version': deployment, 'audit-events': audit};
  const box = ({children, ...props}) => React.createElement('div', props, children);
  const icon = () => React.createElement('span', {'aria-hidden': 'true'});
  const Button = ({children, variant, size, ...props}) => {
    refreshButton = props;
    return React.createElement('button', props, children);
  };
  const moduleFixture = {
    '@tanstack/react-query': {
      useQuery(options) {
        const key = options.queryKey[0] === 'deployment-version' ? options.queryKey[0] : options.queryKey[1];
        queries[key] = options;
        return {...states[key], refetch: () => {refreshes.push(key); return Promise.resolve({});}};
      }
    },
    '@/hooks/useOptionalAuth': {useOptionalAuth: () => ({...auth, getToken: async () => {tokenCalls++; return 'synthetic-token';}})},
    '@/components/ui/card': {Card: box, CardContent: box, CardDescription: box, CardHeader: box, CardTitle: box},
    '@/components/ui/badge': {Badge: box},
    '@/components/ui/button': {Button},
    '@/lib/api': {
      getReplayWorkspace: async () => workspaceData,
      getSystemHealth: async () => {healthCalls++; return emptyQueue;},
      getDeploymentVersion: async () => ({}),
      listWorkspaceAuditEvents: async () => {auditCalls++; return {events: []};},
    },
    'lucide-react': {Activity: icon, CircleAlert: icon, ClipboardList: icon, Clock3: icon, GitCommitHorizontal: icon, RefreshCw: icon},
  };
  const mod = {exports: {}};
  vm.runInThisContext('(function(require,module,exports){'+emitted+'\n})')(
    name => moduleFixture[name] || require(name), mod, mod.exports,
  );
  const html = renderToStaticMarkup(React.createElement(mod.exports.default));
  return {html, queries, refreshes, refreshButton, calls: () => ({tokenCalls, healthCalls, auditCalls})};
}

test('workspace failure reports unknown queue and refresh retries workspace only', () => {
  const r = render({workspace: {isError: true, error: new Error('private-detail-sentinel')}});
  assert.match(r.html, /authorized workspace could not be loaded/);
  assert.match(r.html, /queue state is unknown/i);
  assert.doesNotMatch(r.html, /private-detail-sentinel|No durable jobs/);
  assert.equal(r.queries['system-health'].enabled, false);
  assert.equal(r.queries['audit-events'].enabled, false);
  r.refreshButton.onClick();
  assert.deepEqual(r.refreshes, ['replay-workspace']);
});

test('unsigned-in or loading account never exposes stale cached workspace or queue and disables refresh', () => {
  for (const auth of [{isLoaded:false,userId:undefined}, {isLoaded:true,userId:undefined}]) {
    const r = render({auth, health: {data: emptyQueue}});
    assert.match(r.html, auth.isLoaded ? /Sign in to view/ : /Loading account state/);
    assert.doesNotMatch(r.html, /No durable jobs|Oldest pending job/);
    assert.equal(r.queries['replay-workspace'].enabled, false);
    assert.equal(r.queries['system-health'].enabled, false);
    assert.equal(r.queries['audit-events'].enabled, false);
    assert.equal(r.refreshButton.disabled, true);
    r.refreshButton.onClick();
    assert.deepEqual(r.refreshes, []);
  }
});

test('manually evaluating disabled queue and audit fetch functions cannot request a token or endpoint', async () => {
  const r = render({workspace: {}});
  for (const key of ['system-health', 'audit-events']) {
    await assert.rejects(r.queries[key].queryFn(), /authorized workspace is required/i);
  }
  assert.deepEqual(r.calls(), {tokenCalls: 0, healthCalls: 0, auditCalls: 0});
  assert.match(r.html, /No authorized workspace was returned/);
});

test('health endpoint failure does not imply empty queue and refresh retries authorized health and audit', () => {
  const r = render({health:{isError:true, data:emptyQueue, error:new Error('private-detail-sentinel')}});
  assert.match(r.html, /System health could not be loaded/);
  assert.match(r.html, /does not indicate that the\s*queue is empty/);
  assert.doesNotMatch(r.html, /private-detail-sentinel|No durable jobs/);
  assert.equal(r.queries['system-health'].enabled, true);
  assert.equal(r.queries['audit-events'].enabled, true);
  r.refreshButton.onClick();
  assert.deepEqual(r.refreshes, ['system-health', 'audit-events']);
});

test('absent aggregate response appears unknown rather than empty or blank', () => {
  const r = render({health:{data:{components:[]}}});
  assert.match(r.html, /did not include queue aggregates/);
  assert.match(r.html, /Queue state is unknown/);
  assert.doesNotMatch(r.html, /No durable jobs/);
});

test('valid empty aggregate keeps explicit empty state and owner-scoped cache keys', () => {
  const r = render({health:{data:emptyQueue}});
  assert.match(r.html, /No durable jobs are recorded for this workspace/);
  assert.match(r.html, /Oldest pending job/);
  assert.deepEqual(r.queries['replay-workspace'].queryKey, ['metrictrace', 'replay-workspace', 'synthetic-user']);
  assert.deepEqual(r.queries['system-health'].queryKey, ['metrictrace', 'system-health', 'synthetic-user', 'synthetic-workspace']);
  assert.deepEqual(r.queries['audit-events'].queryKey, ['metrictrace', 'audit-events', 'synthetic-user', 'synthetic-workspace']);
});
