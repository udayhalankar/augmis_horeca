"use client";
import type { SalesDraftStore, SalesLocalDraft } from "@nexahoreca/shared";
const key = (scope: string) => `nexa-sales-drafts:${scope}`;
export const salesDraftStore: SalesDraftStore = {
  async list(scope) { return JSON.parse(localStorage.getItem(key(scope)) || "[]") as SalesLocalDraft[]; },
  async save(scope, draft) {
    const write = async () => { const entries = await this.list(scope); localStorage.setItem(key(scope), JSON.stringify([...entries.filter((e) => e.command_id !== draft.command_id), draft])); };
    if (navigator.locks) await navigator.locks.request(key(scope), write); else await write();
  },
  async remove(scope, id) {
    const remove = async () => localStorage.setItem(key(scope), JSON.stringify((await this.list(scope)).filter((e) => e.command_id !== id)));
    if (navigator.locks) await navigator.locks.request(key(scope), remove); else await remove();
  },
};
