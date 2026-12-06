import test from 'node:test';
import assert from 'node:assert/strict';
import { assertVerifiedRender, AI_PROMPT_VERSION } from '../ai-features.js';
import { SafeError } from '../core.js';

test('AI verifier shows fixed public categories, never model text or invented labels', () => {
  assert.throws(() => assertVerifiedRender({ ok: false, code: 'FEATURE_VERIFICATION_FAILED', categories: ['TREE_DEPTH', 'CODE_EVIDENCE', 'SYNTHETIC_SECRET', 'TREE_DEPTH'], errorCount: 2, pendingCount: 3, reason: 'SYNTHETIC_SECRET' }), error => {
    assert.ok(error instanceof SafeError);
    assert.match(error.message, /业务域 \/ 模块 \/ 功能三层/);
    assert.match(error.message, /缺少合法代码依据/);
    assert.match(error.message, /错误 2，待更新 3/);
    assert.match(error.message, /旧图保持不变/);
    assert.doesNotMatch(error.message, /SYNTHETIC_SECRET/);
    return true;
  });
  assert.throws(() => assertVerifiedRender({ ok: false, categories: ['__proto__'], errorCount: 'SYNTHETIC_SECRET', pendingCount: -1 }), /错误 0，待更新 0/);
});

test('normal renderer result remains unchanged and prompt records corrected tree contract', () => {
  const result = { sourceCommit: 'abc', features: { total: 3 }, htmlBytes: 100 };
  assert.equal(assertVerifiedRender(result), result);
  assert.equal(AI_PROMPT_VERSION, 'yuanwei-features-v3');
});
