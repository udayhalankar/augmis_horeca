import { NextRequest, NextResponse } from "next/server";
import type { TokenPair } from "@nexahoreca/api-client";

const apiUrl = (process.env.API_URL || "http://127.0.0.1:9001").replace(/\/$/, "");
const cookieNames = { access: "nx_access", refresh: "nx_refresh" };
type Context = { params: Promise<{ path: string[] }> };

function error(status: number, code: string, message: string) {
  return NextResponse.json({ error: { code, message } }, { status, headers: { "Cache-Control": "no-store" } });
}

function setSession(response: NextResponse, pair: TokenPair) {
  const common = { httpOnly: true, secure: process.env.NODE_ENV === "production", sameSite: "lax" as const };
  response.cookies.set(cookieNames.access, pair.access_token, { ...common, path: "/api", maxAge: pair.expires_in });
  response.cookies.set(cookieNames.refresh, pair.refresh_token, { ...common, path: "/api/auth", maxAge: pair.refresh_expires_in });
}

function clearSession(response: NextResponse) {
  for (const [name, path] of [[cookieNames.access, "/api"], [cookieNames.refresh, "/api/auth"]]) {
    response.cookies.set(name, "", { path, httpOnly: true, secure: process.env.NODE_ENV === "production", sameSite: "lax", maxAge: 0 });
  }
}

async function handle(request: NextRequest, context: Context) {
  const path = (await context.params).path.join("/");
  const isPost = request.method === "POST";
  const mutation = ["POST", "PUT", "DELETE"].includes(request.method);
  const masterPath = /^masters\/(catalog|lookups\/[a-z-]+|[a-z-]+(?:\/[0-9a-f-]{36}(?:\/bank-account|\/files(?:\/[0-9a-f-]{36})?)?)?)$/.test(path);
  const locationAsset = request.method==='GET' && /^locations\/map-assets\/(?:picker.html|territories.html|leaflet.js|leaflet.css|LICENSE)$/.test(path);
  const operationsPath = /^operations\/(?:catalog|lookups\/(?:inbound-transfers|customers|suppliers|products|warehouses|territories|users)|policy|dashboard\/[a-z_]+(?:\/evidence\/[^/]+(?:\/export)?)?|progress\/(?:sales|purchasing)(?:\/[0-9a-f-]{36})?|daily|storage(?:\/[0-9a-f-]{36})?|capacity-reservations(?:\/[0-9a-f-]{36}\/release)?)$/.test(path);
  const locationPath = /^locations\/(?:config|search|confirm|target|evidence-exceptions|selections\/[0-9a-f-]{36})$/.test(path) || locationAsset;
  const eventPath = /^events\/(?:catalog|dashboard|policy|items(?:\/[0-9a-f-]{36}(?:\/retry)?)?)$/.test(path);
  const auctionPath = /^supplier\/auctions(?:\/(?:notices|[0-9a-f-]{36}(?:\/(?:respond|questions|room|bids))?))?$/.test(path) || /^auctions\/[0-9a-f-]{36}\/(?:candidates|contacts\/[0-9a-f-]{36}|participants(?:\/[0-9a-f-]{36}\/(?:qualify|revoke))?|questions\/[0-9a-f-]{36}\/answer)$/.test(path) || /^auctions(?:\/(?:catalog|analytics|export\/(?:history|comparison|awards)\/(?:csv|xlsx)|lookups\/(?:sources|owners|terms)|sources\/[0-9a-f-]{36}|[0-9a-f-]{36}(?:\/(?:submit|publish|revise|cancel|live|control|evaluation|awards))?))?$/.test(path);
  const bidnetPath = /^bidnet\/(?:overview|settings(?:\/relax|\/restore)?|rules(?:\/company|\/buyer)?|suppliers\/[0-9a-f-]{36}\/deviations|deviations\/[0-9a-f-]{36}\/withdraw|deposits\/[0-9a-f-]{36}|auctions\/[0-9a-f-]{36}\/deposits|compliance\/documents(?:\/[0-9a-f-]{36}\/(?:review|file))?|team(?:\/roles|\/members(?:\/[0-9a-f-]{36})?)?|chains(?:\/test|\/[0-9a-f-]{36})?|auctions\/[0-9a-f-]{36}\/(?:scorecard(?:\/submit)?|suppliers\/[0-9a-f-]{36}\/documents\/(?:onboarding|certificate|bidnet)\/[0-9a-f-]{36})|contracts(?:\/[0-9a-f-]{36}(?:\/(?:submit|decision|send|next-bidder|new-event|withdraw|quotes\/request|quotes\/decide|documents(?:\/(?:[0-9a-f]{32}(?:\/remove)?|signed))?))?)?|cases(?:\/[0-9a-f-]{36}(?:\/(?:messages|close|change-request|reopen|escalate|tag|files\/[0-9a-f]{32}))?)?)$/.test(path) || /^supplier\/bidnet\/(?:overview|compliance(?:\/[0-9a-f-]{36}\/file)?|contracts\/[0-9a-f-]{36}(?:\/(?:respond|signed|sign-code|quote|attachments\/[0-9a-f]{32}))?|cases(?:\/[0-9a-f-]{36}\/(?:messages|reopen|files\/[0-9a-f]{32}))?)$/.test(path);
  const bidnetUpload = /^bidnet\/(?:contracts\/[0-9a-f-]{36}\/documents|cases\/[0-9a-f-]{36}\/messages)$/.test(path) || /^supplier\/bidnet\/(?:compliance|contracts\/[0-9a-f-]{36}\/(?:respond|sign-code)|cases\/[0-9a-f-]{36}\/messages)$/.test(path);
  const bidnetDownload = /^bidnet\/(?:contracts\/[0-9a-f-]{36}\/documents\/(?:[0-9a-f]{32}|signed)|cases\/[0-9a-f-]{36}\/files\/[0-9a-f]{32}|compliance\/documents\/[0-9a-f-]{36}\/file|auctions\/[0-9a-f-]{36}\/suppliers\/[0-9a-f-]{36}\/documents\/(?:onboarding|certificate|bidnet)\/[0-9a-f-]{36})$/.test(path) || /^supplier\/bidnet\/(?:compliance\/[0-9a-f-]{36}\/file|contracts\/[0-9a-f-]{36}\/(?:signed|attachments\/[0-9a-f]{32})|cases\/[0-9a-f-]{36}\/files\/[0-9a-f]{32})$/.test(path);
  const auctionExport = /^auctions\/export\/(?:history|comparison|awards)\/(?:csv|xlsx)$/.test(path);
  const securityPath = /^security\/(?:policy|controls|sessions(?:\/[0-9a-f-]{36}\/revoke)?|password)$/.test(path);
  const organisationPath = /^admin\/organisation(?:\/(?:users|(?:units|positions|assignments)(?:\/[0-9a-f-]{36})?))?$/.test(path);
  const adminPath = organisationPath || /^admin\/(catalog|permissions|users|roles|sequences|financial-years|settings|audit)(?:\/[0-9a-f-]{36})?$/.test(path);
  const pricingPath = /^pricing\/(catalog|calculator-schema|calculate|basket|policy|price-items|customer-prices|category-discounts|quantity-slabs|promotions)(?:\/[0-9a-f-]{36})?$/.test(path)
    || /^(crm|sales|commerce)\/pricing(?:\/basket)?$/.test(path);
  const crmPath = /^crm\/discovery\/(policy|search)$/.test(path) || /^crm\/(catalog|policy|dashboard|field-state|lookups\/(executives|customers|prospects|visits|opportunities)|prospects\/import-preview|prospects\/import|attendance\/(start|end)|visits\/(?:start|nearby)|(?:prospects|allocations|locations|work-plans|opportunities|samples|expenses|targets|attendance|visits)(?:\/[0-9a-f-]{36}(?:\/(?:finish|notes|decision|convert|reassign|files(?:\/[0-9a-f-]{36})?))?)?)$/.test(path);
  const migrationPath = /^migration\/(?:catalog|guide|templates\/[a-z-]+\.csv|demo(?:\/(?:logins|sample-pack\.zip))?|projects(?:\/[0-9a-f-]{36}(?:\/(?:report|approve|submit|return|abandon|preview\/[a-z-]+))?)?|batches\/[0-9a-f-]{36}(?:\/(?:commit|withdraw|report\.csv))?)$/.test(path);
  const financePortal = /^portal\/finance\/(?:statement|invoices\/[0-9a-f-]{36}\/print)$/.test(path) || path==='supplier/finance/statement';
  const financePath = /^finance\/(activate|credit-controls|catalog|status|dashboard|aging|statement|gst|documents(?:\/[0-9a-f-]{36}(?:\/(?:review|allocate|tax-review|print))?)?|banks|receipts|opening-payments|credit-notes|refunds|debit-notes|payments(?:\/[0-9a-f-]{36}\/review)?|transfers|assign-bank|bank-statements(?:\/[0-9a-f-]{36}\/close)?|bank-lines\/[0-9a-f-]{36}\/unmatch|match|bank-charge|synchronize|book-lines|lookups\/[a-z-]+|export\/(?:gst|aging|statement))$/.test(path);
  const salesPath = /^sales\/(catalog|overview|approvals|lookups\/(customers|orders|opportunities|addresses)|credit-positions|repeat-profiles(?:\/[0-9a-f-]{36})?|repeat\/generate|repeat\/reminders(?:\/[0-9a-f-]{36}\/dismiss)?|demand\/[0-9a-f-]{36}|(?:quotations|orders)(?:\/[0-9a-f-]{36}(?:\/(?:submit|review|convert|confirm|release-credit|approve-credit|handoff|close|cancel|repeat|revisions(?:\/[0-9]+)?))?)?)$/.test(path) || /^(crm|commerce)\/orders$/.test(path);
  const storefrontPublic = /^public\/stores\/[a-z0-9-]{3,60}(?:\/(?:categories|products|images\/[0-9a-f-]{36}|items\/[A-Za-z0-9_.-]{1,120}|items\/[0-9a-f-]{36}\/reviews|documents\/[0-9a-f-]{36}))?$/.test(path);
  const auctionBoardPublic = /^public\/auction-board\/[a-z0-9-]{3,60}$/.test(path);
  const autoSourcingPath = /^auto-sourcing\/(?:policy(?:\/(?:submit|withdraw|suspend))?|run|batches|board-link)$/.test(path);
  const wmsPath = /^wms\/(catalog|balances(?:\/paged)?|ledger|lookups\/(products|suppliers|warehouses|bins|purchase-orders|asns|po-lines|receipt-lines)|requirements(?:\/refresh)?|receiving|qc|putaway|bin-transfer|stock-transfer|disposition|adjustment|cycle-count|orders(?:\/[0-9a-f-]{36}(?:\/(?:reserve|release|pick|pack|dispatch))?)?|operations(?:\/[0-9a-f-]{36}(?:\/(?:receive-transfer|submit-count|review))?)?)$/.test(path);
  const orderSchedulePath=/^commerce\/admin\/orders\/[0-9a-f-]{36}\/schedule$/.test(path);
  const srmPath=/^srm\/agreements(?:\/(?:catalog|call-off|[0-9a-f-]{36}\/withdraw))?$/.test(path)||/^srm\/(catalog|adhoc-requirements|map-requirement|requirement-matches|replenishment(?:\/evaluate)?|requirements|requisitions|rfqs(?:\/[0-9a-f-]{36}\/comparison)?|quotations|awards|purchase-orders|asns|invoices|payments|access|receipts|performance|lookups\/[a-z-]+|documents\/(?:requisitions|rfqs|quotations|awards|purchase-orders|asns|invoices|payments)(?:\/[0-9a-f-]{36})?|documents\/[0-9a-f-]{36}\/(?:submit|review|distribute|acknowledge|track|match|submit-invoice|accept-nonstock|cancel))$/.test(path)||/^supplier\/(me|catalog|performance|lookups\/[a-z-]+|quotations|asns|invoices|documents\/(?:rfqs|quotations|purchase-orders|asns|invoices|payments)|documents\/item\/[0-9a-f-]{36}|documents\/[0-9a-f-]{36}(?:\/(?:acknowledge|track))?)$/.test(path);
  const marketplacePath = /^portal\/marketplace\/(?:options|products|requests(?:\/[0-9a-f-]{36}(?:\/(?:pay|cancel|files(?:\/[0-9a-f-]{36})?))?)?)$/.test(path) || path === 'marketplace/requests';
  const insightsPath = path === 'insights/overview' && request.method === 'GET';
  const resetPath = /^auth\/password-reset\/(?:request|complete|[A-Za-z0-9_-]{30,64})$/.test(path);
  const reclaimPublic = /^reclaim\/public\/(?:options|places(?:\/(?:search|adopt))?|register|phone\/(?:start|verify|registration)|invitations\/[A-Za-z0-9_-]{20,64}(?:\/accept)?)$/.test(path);
  const reclaimPath = reclaimPublic || /^reclaim\/(?:portal\/(?:me|places|business|provider|offer|profile|notifications|suggestions(?:\/(?:service|place))?|places\/(?:lookup|search|adopt|[0-9a-f-]{36}\/temples)|providers\/[0-9a-f-]{36}|updates(?:\/(?:seen|opened))?|team(?:\/[0-9a-f-]{36})?|documents(?:\/[0-9a-f-]{36})?|requests(?:\/[0-9a-f-]{36}(?:\/(?:cancel|remove|accept|pay|complete|review))?)?|work(?:\/[0-9a-f-]{36}(?:\/(?:responses|withdraw|delivered|start|location|review\/reply))?)?|jobs\/[0-9a-f-]{36}\/(?:meeting|dispute(?:\/reply)?|files(?:\/[0-9a-f-]{36})?))|admin\/(?:setup|settings|offers(?:\/[0-9a-f-]{36})?|services(?:\/[0-9a-f-]{36}(?:\/proposal)?)?|cities(?:\/import|\/[0-9a-f-]{36}(?:\/proposal)?)?|reviews\/[0-9a-f-]{36}|accounts(?:\/[0-9a-f-]{36}(?:\/(?:decision|gst-check|pan|subscriptions|requested-services|qualification-checked|documents\/[0-9a-f-]{36}|members\/[0-9a-f-]{36}\/reset-link))?)?|cases(?:\/[0-9a-f-]{36}(?:\/decision)?)?|disputes(?:\/[0-9a-f-]{36}\/assign)?)|arbitration\/disputes(?:\/[0-9a-f-]{36}(?:\/decision)?)?)$/.test(path);
  const reclaimUpload = path === 'reclaim/portal/documents' || /^reclaim\/portal\/jobs\/[0-9a-f-]{36}\/files$/.test(path);
  const reclaimDownload = request.method === 'GET' && /^reclaim\/(?:portal\/documents\/[0-9a-f-]{36}|portal\/providers\/[0-9a-f-]{36}\/photo|portal\/jobs\/[0-9a-f-]{36}\/files\/[0-9a-f-]{36}|admin\/accounts\/[0-9a-f-]{36}\/documents\/[0-9a-f-]{36}|admin\/cases\/[0-9a-f-]{36}\/files\/[0-9a-f-]{36}|arbitration\/disputes\/[0-9a-f-]{36}\/files\/[0-9a-f-]{36})$/.test(path);
  const purchaseInfoPath = request.method === 'GET' && path === 'procurement/product-purchases';
  const marketDataPath = /^market-data\/(?:summary|territories(?:\/cities|\/generate|\/map|\/search|\/[A-Z]{3}-[0-9]{2}\/outlets)?|outlets(?:\/batch|\/fill-pincodes|\/export\.csv|\/check-emails|\/[0-9a-f-]{36}(?:\/restore)?)?|contact-blocks(?:\/import|\/check-list|\/[0-9a-f-]{36})?|post-offices(?:\/import)?)$/.test(path);
  const unsubscribePublic = path === "public/unsubscribe" && request.method === "POST";
  const competitorPath = /^competitor-watch\/(?:status|sites(?:\/[0-9a-f-]{36}(?:\/run)?)?|runs(?:\/[0-9a-f-]{36}(?:\/stop)?)?|prices(?:\/import|\/[0-9a-f-]{36}(?:\/(?:history|match))?)?|suggestions(?:\/[0-9a-f-]{36}(?:\/(?:review|picture))?)?)$/.test(path);
  const commercePath = marketplacePath || /^commerce\/admin\/catalog\/(?:meta|categories|approvals|import(?:\/template\.csv)?|products(?:\/[0-9a-f-]{36})?|configurable(?:\/[0-9a-f-]{36})?|sets(?:\/[0-9a-f-]{36})?)$/.test(path) || /^commerce\/admin\/(?:settings|waiting-orders|allocate-waiting|access|media|quotations|enquiries(?:\/[0-9a-f-]{36}\/(?:review|files\/[0-9a-f-]{36}))?)$/.test(path) || /^portal\/(?:me|price|cart(?:\/quote)?|checkout|orders(?:\/[0-9a-f-]{36}(?:\/(?:reorder|cancel))?)?|account|statement|wishlist(?:\/[0-9a-f-]{36})?|reviews\/[0-9a-f-]{36}|enquiries(?:\/[0-9a-f-]{36}\/(?:submit|files(?:\/[0-9a-f-]{36})?))?)$/.test(path) || /^commerce\/admin\/reviews(?:\/[0-9a-f-]{36}\/status)?$/.test(path);
  const onboardingPublic = /^public\/suppliers\/[a-z0-9-]{3,60}(?:\/(?:start|application|submit|documents(?:\/[0-9a-f-]{36})?))?$/.test(path) || /^public\/supplier-invites\/[A-Za-z0-9_-]{20,64}(?:\/opt-out)?$/.test(path);
  const supplierFinderPath = /^supplier-finder\/(?:status|coverage|mailer|leads\/(?:bulk-review|bulk-invite|follow-ups)|searches(?:\/[0-9a-f-]{36}(?:\/stop)?)?|leads(?:\/[0-9a-f-]{36}(?:\/(?:review|invite|invitation-preview))?)?|optouts(?:\/[0-9a-f-]{36})?)$/.test(path);
  const onboardingPath = /^onboarding\/(?:catalog|settings|alerts|applications(?:\/[0-9a-f-]{36}(?:\/(?:bank|procurement|finance|approve|activate|link|request-changes))?)?|documents\/[0-9a-f-]{36}(?:\/verify)?|suppliers\/[0-9a-f-]{36}\/renewal)$/.test(path) || /^supplier\/onboarding(?:\/renewal)?$/.test(path);
  const logisticsPath = /^logistics\/(?:catalog|kpis|handoffs|lookups\/[a-z-]+|evidence\/[0-9a-f-]{36}|(?:deliveries|runs|collections|freight)(?:\/[0-9a-f-]{36}(?:\/(?:edit|sequence|start|complete|cancel-run|collection-terms|coordinates|check-in|pod|reschedule|return|cancel|review|evidence))?)?)$/.test(path);
  const reportPath = request.method === "GET" && /^reports\/(?:catalog|run\/[a-z-]+|lookups\/[a-z-]+\/(?:territory|role|customer|supplier|product)|export\/[a-z-]+\/(?:csv|xlsx))$/.test(path);
  const towerPath = request.method === "GET" && /^control-tower\/(?:report|evidence\/[a-z_]+)$/.test(path);
  const documentPath = /^documents\/(?:catalog|dashboard|upload|lookups\/[a-z_]+|legacy(?:\/[a-z_]+\/[0-9a-f-]{36})?|categories(?:\/[0-9a-f-]{36})?|records(?:\/[0-9a-f-]{36}(?:\/(?:metadata|versions(?:\/[0-9]+\/download)?))?)?)$/.test(path);
  const documentUpload = /^documents\/(?:upload|records\/[0-9a-f-]{36}\/versions)$/.test(path);
  const documentDownload = /^documents\/(?:legacy\/[a-z_]+\/[0-9a-f-]{36}|records\/[0-9a-f-]{36}\/versions\/[0-9]+\/download)$/.test(path);
  const workPath = /^work\/(?:catalog|dashboard|evaluate|unread-count|outbox|lookups\/(?:users|roles)|rules(?:\/[a-z_]+)?|tasks(?:\/[0-9a-f-]{36}(?:\/action)?)?|notifications(?:\/[0-9a-f-]{36}\/(?:read|retry))?)$/.test(path);
  const approvalPath = /^approvals\/processes$/.test(path) || /^approvals\/(?:catalog|refresh|dashboard|requests(?:\/[0-9a-f-]{36}(?:\/decision)?)?|matrices(?:\/[0-9a-f-]{36})?|delegations(?:\/[0-9a-f-]{36}\/revoke)?|proposals|lookups\/[a-z-]+)$/.test(path);
  const servicePath = /^service\/(?:catalog|lookups\/(?:inbound-transfers|customers|suppliers|products|warehouses|territories|users)|policy|dashboard|lookups\/[a-z-]+|orders\/[0-9a-f-]{36}|notifications\/retry|tracking\/[0-9a-f-]{36}|cases(?:\/[0-9a-f-]{36}(?:\/(?:refunds|update|comment|authorize-return|review-return|receive|inspect|disposition|resolve|link-refund|close|attachments(?:\/[0-9a-f-]{36})?))?)?)$/.test(path);
  const serviceTracking = /^service\/tracking\/[0-9a-f-]{36}$/.test(path) && request.method === 'GET';
  const serviceUpload = /^service\/cases\/[0-9a-f-]{36}\/attachments$/.test(path);
  const publicGet = locationAsset || serviceTracking || ["health", "ready"].includes(path) || ((storefrontPublic || auctionBoardPublic) && request.method === "GET");
  const getAllowed = publicGet || ["auth/me", "platform/overview", "platform/users", "platform/roles", "platform/audit", "sync/notes"].includes(path)
    || /^platform\/modules\/[a-z]+$/.test(path);
  const postAllowed = ["auth/login", "auth/refresh", "auth/logout", "sync/operations"].includes(path);
  if (!(purchaseInfoPath || marketDataPath || unsubscribePublic || resetPath || reclaimPath || insightsPath || supplierFinderPath || bidnetPath || competitorPath || operationsPath || locationPath || auctionPath || autoSourcingPath || eventPath || securityPath || reportPath || towerPath || documentPath || workPath || approvalPath || servicePath || migrationPath || financePortal || financePath || logisticsPath || masterPath || adminPath || pricingPath || crmPath || salesPath || commercePath || wmsPath || srmPath || orderSchedulePath || onboardingPath || onboardingPublic) && ((isPost && !postAllowed) || (!isPost && !getAllowed) || ["PUT", "DELETE"].includes(request.method))) return error(404, "not_found", "This endpoint does not exist.");
  if (mutation) {
    // Next's internal URL can use localhost even when a browser connects to
    // 127.0.0.1. Host is the browser-facing authority; production proxies set
    // APP_ORIGIN explicitly so TLS termination is handled correctly.
    // Behind a tunnel or TLS proxy (e.g. testing the RECLAIM phone app) the browser uses https while Next sees http: accept the forwarded scheme for the same host.
    const host = request.headers.get("host"); const forwarded = request.headers.get("x-forwarded-proto");
    const expected = process.env.APP_ORIGIN ? [process.env.APP_ORIGIN] : [`${request.nextUrl.protocol}//${host}`, ...(forwarded ? [`${forwarded.split(",")[0].trim()}://${host}`] : [])];
    if (!expected.includes(request.headers.get("origin") || "")) return error(403, "invalid_origin", "This request origin is not allowed.");
  }
  const token = request.cookies.get(cookieNames.access)?.value;
  const refresh = request.cookies.get(cookieNames.refresh)?.value;
  if (path === "auth/logout" && !refresh) {
    const response = new NextResponse(null, { status: 204 });
    clearSession(response);
    return response;
  }
  if ((path === "auth/refresh" && !refresh) || (!publicGet && !onboardingPublic && !reclaimPublic && !unsubscribePublic && !path.startsWith("auth/") && !token) || (path === "auth/me" && !token)) {
    return error(401, "authentication_required", "Please sign in to continue.");
  }
  let body: string | ArrayBuffer | undefined;
  let contentType = "application/json";
  if (mutation && request.method !== "DELETE") {
    if (["auth/refresh", "auth/logout"].includes(path)) {
      body = JSON.stringify({ refresh_token: refresh });
    } else {
      contentType = request.headers.get("content-type") || "";
      const logisticsUpload = /^logistics\/deliveries\/[0-9a-f-]{36}\/evidence$/.test(path);
      const migrationUpload = /^migration\/projects\/[0-9a-f-]{36}\/preview\/[a-z-]+$/.test(path);
      const marketUpload = path === "market-data/post-offices/import";
      const blockUpload = path === "market-data/contact-blocks/import";
      const upload = isPost && contentType.startsWith("multipart/form-data;") && (marketUpload || blockUpload || bidnetUpload || path === "commerce/admin/catalog/import" || reclaimUpload || documentUpload || serviceUpload || migrationUpload || logisticsUpload || /^public\/suppliers\/[a-z0-9-]{3,60}\/documents$/.test(path) || /^(masters\/products\/[0-9a-f-]{36}\/files|crm\/expenses\/[0-9a-f-]{36}\/files|crm\/prospects\/import-preview|portal\/enquiries\/[0-9a-f-]{36}\/files|portal\/marketplace\/requests\/[0-9a-f-]{36}\/files)$/.test(path) && contentType.startsWith("multipart/form-data;"));
      if (!upload && !contentType.startsWith("application/json")) return error(415, "invalid_content_type", "Use JSON for this request.");
      const limit = upload ? (marketUpload ? 30 : logisticsUpload ? 6 : 11) * 1024 * 1024 : path === "market-data/contact-blocks/check-list" ? 3 * 1024 * 1024 : path === "crm/prospects/import" ? 2 * 1024 * 1024 : path === "market-data/outlets/batch" ? 4 * 1024 * 1024 : 256 * 1024;
      if (Number(request.headers.get("content-length") || 0) > limit) return error(413, "request_too_large", "The submitted data is too large.");
      // Bound the stream even when Content-Length is omitted or inaccurate.
      const reader = request.body?.getReader();
      const chunks: Uint8Array[] = [];
      let length = 0;
      if (reader) for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        length += value.byteLength;
        if (length > limit) { await reader.cancel(); return error(413, "request_too_large", "The submitted data is too large."); }
        chunks.push(value);
      }
      const bytes = new Uint8Array(length);
      let offset = 0;
      for (const chunk of chunks) { bytes.set(chunk, offset); offset += chunk.byteLength; }
      body = bytes.buffer;
    }
  }
  try {
    const upstream = await fetch(`${apiUrl}/api/v1/${path}${request.nextUrl.search}`, {
      method: request.method, cache: "no-store", redirect: "error", signal: AbortSignal.timeout(path === 'crm/discovery/search' || /^public\/stores\/[^/]+\/(?:products|categories|items\/[^/]+)$/.test(path) ? 30000 : path === 'approvals/refresh' ? 60000 : (migrationPath || path === 'market-data/post-offices/import' || path === 'market-data/outlets/fill-pincodes' || path === 'market-data/outlets/export.csv' || path === 'market-data/outlets/check-emails' || path === 'market-data/contact-blocks/check-list' || path === 'commerce/admin/catalog/import') ? 600000 : (path === 'market-data/outlets/batch' || path.startsWith('market-data/territories')) ? 60000 : (reportPath || auctionExport || path === "srm/replenishment/evaluate") ? 60000 : path === "crm/prospects/import" || onboardingPublic ? 60000 : 10000),
      headers: { ...(serviceTracking ? {"X-Service-Key": request.headers.get("x-service-key") || ""} : {}), ...(body !== undefined ? { "Content-Type": contentType } : {}), ...(token ? { Authorization: `Bearer ${token}` } : {}), ...(onboardingPublic && request.headers.get("x-onboarding-key") ? {"X-Onboarding-Key": request.headers.get("x-onboarding-key")!} : {}) }, body,
    });
    if (upstream.ok && locationAsset) return new NextResponse(upstream.body,{status:upstream.status,headers:{'Content-Type':upstream.headers.get('content-type')||'application/octet-stream','Cache-Control':'public, max-age=604800','X-Content-Type-Options':'nosniff','Referrer-Policy':'strict-origin-when-cross-origin'}});
    if (path === "auth/logout") {
      const response = new NextResponse(null, { status: upstream.ok ? 204 : upstream.status });
      clearSession(response);
      return response;
    }
    if (upstream.ok && (reclaimDownload || path === 'commerce/admin/catalog/import/template.csv' || path === 'market-data/outlets/export.csv' || /^competitor-watch\/suggestions\/[0-9a-f-]{36}\/picture$/.test(path) || operationsPath && path.endsWith('/export') || auctionExport || /^reports\/export\/[a-z-]+\/(?:csv|xlsx)$/.test(path) || documentDownload || bidnetDownload || /^service\/cases\/[0-9a-f-]{36}\/attachments\/[0-9a-f-]{36}$/.test(path) || /^migration\/(?:batches\/[0-9a-f-]{36}\/report\.csv|templates\/[a-z-]+\.csv|demo\/(?:logins|sample-pack\.zip))$/.test(path) || /^finance\/(?:export\/(?:gst|aging|statement)|documents\/[0-9a-f-]{36}\/print)$/.test(path) || /^portal\/finance\/(?:statement|invoices\/[0-9a-f-]{36}\/print)$/.test(path) || path === "supplier/finance/statement" || /^logistics\/evidence\/[0-9a-f-]{36}$/.test(path) || /^(?:public\/suppliers\/[a-z0-9-]{3,60}\/documents|onboarding\/documents|public\/stores\/[a-z0-9-]{3,60}\/documents)\/[0-9a-f-]{36}$/.test(path) || /^(masters\/products|crm\/expenses|portal\/enquiries|portal\/marketplace\/requests|commerce\/admin\/enquiries)\/[0-9a-f-]{36}\/files\/[0-9a-f-]{36}$/.test(path) || /^public\/stores\/[a-z0-9-]{3,60}\/images\/[0-9a-f-]{36}$/.test(path) || path === "portal/statement") && request.method === "GET") {
      return new NextResponse(upstream.body, { status: upstream.status, headers: {
        "Content-Type": upstream.headers.get("content-type") || "application/octet-stream",
        "Content-Disposition": upstream.headers.get("content-disposition") || "attachment",
        "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
      } });
    }
    const data = await upstream.json();
    // RECLAIM's mobile sign-in and registration also start a session when they succeed; the tokens go into cookies, never to the page.
    const reclaimSession = ["reclaim/public/phone/verify", "reclaim/public/register"].includes(path) && upstream.ok && typeof data?.access_token === "string";
    const isSession = ["auth/login", "auth/refresh"].includes(path) || reclaimSession;
    const visible = reclaimSession ? Object.fromEntries(Object.entries(data).filter(([key]) => key !== "access_token" && key !== "refresh_token")) : isSession && upstream.ok ? { user: data.user } : data;
    const response = NextResponse.json(visible, {
      status: upstream.status, headers: { "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff" },
    });
    if (isSession && upstream.ok) setSession(response, data as TokenPair);
    if (path === "auth/refresh" && upstream.status === 401) clearSession(response);
    return response;
  } catch {
    const response = error(503, "api_unavailable", "Cannot reach NexaHORECA. Please try again shortly.");
    if (path === "auth/logout") clearSession(response);
    return response;
  }
}

export const GET = handle;
export const POST = handle;
export const PUT = handle;
export const DELETE = handle;






