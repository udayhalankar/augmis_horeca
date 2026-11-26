import { ApiError } from "@nexahoreca/api-client";
export function crmError(error: unknown) { return error instanceof ApiError ? [error.message, ...(error.fields || []).map((f) => `${f.field}: ${f.message}`)].join("\n") : error instanceof Error ? error.message : "Cannot complete this action."; }
