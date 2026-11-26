import assert from 'node:assert/strict';
import {test} from 'node:test';
import {renderToStaticMarkup} from 'react-dom/server';
import {Button, FieldLabel, FormActions} from '../../src/components/ui/form';
import {FormField} from '../../src/components/ui/form-field';
import {RecordTable} from '../../src/components/ui/data-table';

// Static rendering checks the actual shared components. Playwright covers
// hydration, focus, combobox selection, tab navigation and modal interaction.
test('action buttons do not accidentally submit a business form', () => {
  const html = renderToStaticMarkup(<FormActions><Button disabled>Saving</Button><Button type="submit" variant="secondary">Save</Button></FormActions>);
  assert.match(html, /type="button"/);
  assert.match(html, /disabled=""/);
  assert.match(html, /type="submit"/);
  assert.match(html, /button-secondary/);
});

test('required label keeps its marker inside the label text', () => {
  const html = renderToStaticMarkup(<FieldLabel htmlFor="customer" required>Customer</FieldLabel>);
  assert.match(html, /for="customer"/);
  assert.match(html, /Customer<span class="ui-required" aria-hidden="true"> \*<\/span><\/span>/);
  assert.doesNotMatch(renderToStaticMarkup(<FieldLabel>Note</FieldLabel>), /ui-required/);
});

test('form fields associate unique labels with their native controls', () => {
  const html = renderToStaticMarkup(<><FormField label="Quantity" required><input required type="number" min="1" /></FormField><FormField label="Note"><textarea /></FormField></>);
  const labels = [...html.matchAll(/for="([^"]+)"/g)].map(m => m[1]);
  assert.equal(labels.length, 2);
  assert.notEqual(labels[0], labels[1]);
  for (const id of labels) assert.ok(html.includes(`id="${id}"`));
  assert.match(html, /aria-label="Quantity"/);
  assert.match(html, /required=""/);
});

test('record tables expose native column headers and a named scroll region', () => {
  const html = renderToStaticMarkup(<RecordTable label="Purchase orders" headings={['Order', 'Supplier']} rows={[[<a href="/procurement" key="order">PO-001</a>, 'Bharat Packaging']]} />);
  assert.match(html, /role="region" aria-label="Purchase orders" tabindex="0"/);
  assert.equal((html.match(/scope="col"/g) || []).length, 2);
  assert.match(html, /<tbody><tr><td><a href="\/procurement">PO-001<\/a>/);
  assert.doesNotMatch(html, /No matching records/);
});

test('empty reports explain the absence of records and escape imported text', () => {
  const empty = renderToStaticMarkup(<RecordTable headings={['Customer']} rows={[]} />);
  assert.match(empty, /No matching records\./);
  const imported = renderToStaticMarkup(<RecordTable headings={['Customer']} rows={[["<script>alert('x')</script>"]]} />);
  assert.doesNotMatch(imported, /<script>/);
  assert.match(imported, /&lt;script&gt;/);
});
