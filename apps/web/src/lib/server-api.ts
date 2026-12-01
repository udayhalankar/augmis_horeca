/* Server-side reads of public storefront data, so pages arrive with real content for search engines and link previews. */

const API = (process.env.API_URL || "http://127.0.0.1:9001").replace(/\/$/, "");
/** Public address of this site, used for canonical links, sitemap and share previews. */
export const SITE_ORIGIN = (process.env.APP_ORIGIN || "http://127.0.0.1:4000").replace(/\/$/, "");

/** `null` = the API says it does not exist (404); `undefined` = could not be read right now (the browser retries). */
export async function publicGet<T>(path: string, revalidate = 300): Promise<T | null | undefined> {
  try {
    const response = await fetch(`${API}/api/v1/${path}`, {next: {revalidate}, signal: AbortSignal.timeout(20000)});
    if (response.status === 404) return null;
    if (!response.ok) return undefined;
    return await response.json() as T;
  } catch {
    return undefined;
  }
}

/** Absolute URL for an API-relative asset such as `/public/stores/x/images/id`. */
export const absolute = (apiPath: string) => `${SITE_ORIGIN}/api${apiPath}`;

/** JSON-LD script payload, escaped so content cannot close the script tag. */
export const jsonLd = (data: unknown) => ({__html: JSON.stringify(data).replace(/</g, "\\u003c")});
