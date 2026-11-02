import assert from "node:assert/strict";
import test from "node:test";
import { enqueueCRMNote, synchronizeCRMNotes, type CRMNoteDraft, type CRMNoteStore } from "../src/index.ts";
function store(): CRMNoteStore {
  const scopes = new Map<string, CRMNoteDraft[]>();
  return { async list(scope) { return scopes.get(scope) || []; }, async put(scope, draft) { scopes.set(scope, [...(scopes.get(scope) || []), draft]); }, async remove(scope, id) { scopes.set(scope, (scopes.get(scope) || []).filter((r) => r.command_id !== id)); } };
}
const draft = { visit_id: 'visit-1', command_id: 'stable-command', version: 1, notes: 'Discussed supplies' };
test('CRM note retries preserve command IDs when an acknowledgement is lost', async () => {
  const queue = store(); await enqueueCRMNote(queue, 'company:executive', draft);
  await assert.rejects(synchronizeCRMNotes(queue, 'company:executive', async () => { throw new Error('response lost'); }));
  assert.equal((await queue.list('company:executive'))[0].command_id, 'stable-command');
  const sent: string[] = []; await synchronizeCRMNotes(queue, 'company:executive', async (d) => { sent.push(d.command_id); });
  assert.deepEqual(sent, ['stable-command']); assert.deepEqual(await queue.list('company:executive'), []);
});
test('CRM note conflicts retain drafts and company/user scopes remain separate', async () => {
  const queue = store(); await enqueueCRMNote(queue, 'a:one', draft); await enqueueCRMNote(queue, 'a:two', { ...draft, command_id: 'other' });
  await assert.rejects(synchronizeCRMNotes(queue, 'a:one', async () => { throw { status: 409 }; }));
  assert.equal((await queue.list('a:one')).length, 1); assert.equal((await queue.list('a:two')).length, 1);
  await assert.rejects(enqueueCRMNote(queue, 'a:one', { ...draft, command_id: 'replacement' }));
  assert.equal((await queue.list('a:one'))[0].command_id, draft.command_id);
});
test('CRM queue rejects empty notes and requires the captured record version', async () => {
  await assert.rejects(enqueueCRMNote(store(), 'a:b', { ...draft, notes: '' }));
  await assert.rejects(enqueueCRMNote(store(), 'a:b', { ...draft, version: 0 }));
});
