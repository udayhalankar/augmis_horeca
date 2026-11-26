/** Convert explicit wall-clock scheduling without silently using the browser zone. */
export function auctionWallTime(iso: string, zone: string): string {
  const parts = new Intl.DateTimeFormat('en-CA', {timeZone:zone, year:'numeric', month:'2-digit', day:'2-digit', hour:'2-digit', minute:'2-digit', hourCycle:'h23'}).formatToParts(new Date(iso));
  const value = (key:string) => parts.find(p=>p.type===key)!.value;
  return `${value('year')}-${value('month')}-${value('day')}T${value('hour')}:${value('minute')}`;
}

export function auctionInstant(wall: string, zone: string): string {
  if (!/^\d{4}-\d\d-\d\dT\d\d:\d\d$/.test(wall)) throw new Error('Enter a complete opening and closing date/time.');
  const base = Date.parse(wall+'Z');
  if (!Number.isFinite(base)) throw new Error('Enter a valid scheduling date/time.');
  const offsets = new Set([-86400000,0,86400000].map(delta => {
    const sample=base+delta;
    return Date.parse(auctionWallTime(new Date(sample).toISOString(),zone)+'Z')-sample;
  }));
  const matches=[...offsets].map(offset=>new Date(base-offset).toISOString()).filter(iso=>auctionWallTime(iso,zone)===wall);
  if(matches.length!==1) throw new Error('This local time is missing or ambiguous because of a timezone clock change. Choose another time.');
  return matches[0];
}
