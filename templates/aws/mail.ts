import { test } from '@playwright/test';

export type Mail = { id: string; from: string; to: string; subject: string; body: string; timestamp: string };

// Minimal MIME reader for LocalStack's SES store (the BE sends raw MIME via SendRawEmail; SendEmail mails have fields).
// RFC 2047: whitespace between two adjacent encoded-words is not part of the text ("=?…?= =?…?=" → one string)
const decodeWords = (s: string) =>
  s.replace(/(\?=)\s+(=\?)/g, '$1$2').replace(/=\?([^?]+)\?([BbQq])\?([^?]*)\?=/g, (_, cs: string, enc: string, txt: string) =>
    Buffer.from(enc.toUpperCase() === 'B' ? txt : txt.replace(/_/g, ' ').replace(/=([0-9A-F]{2})/gi, (_m, h) => String.fromCharCode(parseInt(h, 16))),
      enc.toUpperCase() === 'B' ? 'base64' : 'binary').toString(/utf-?8/i.test(cs) ? 'utf8' : 'latin1'));
function parse(raw: string): { headers: Record<string, string>; body: string } {
  const [head, ...rest] = raw.replace(/\r\n/g, '\n').split('\n\n');
  const headers: Record<string, string> = {};
  for (const line of head.replace(/\n[ \t]+/g, ' ').split('\n')) {
    const i = line.indexOf(':');
    if (i > 0) headers[line.slice(0, i).toLowerCase()] = decodeWords(line.slice(i + 1).trim());
  }
  let body = rest.join('\n\n');
  const ct = headers['content-type'] ?? '';
  const boundary = /boundary="?([^";]+)"?/i.exec(ct)?.[1];
  if (boundary) {
    return { headers, body: body.split(`--${boundary}`).slice(1, -1).map((p) => parse(p.replace(/^\n/, '')).body).join('\n') };
  }
  const cte = (headers['content-transfer-encoding'] ?? '').toLowerCase();
  if (cte === 'base64') body = Buffer.from(body.replace(/\s/g, ''), 'base64').toString('utf8');
  else if (cte === 'quoted-printable') body = Buffer.from(body.replace(/=\n/g, '').replace(/=([0-9A-F]{2})/gi, (_m, h) => String.fromCharCode(parseInt(h, 16))), 'binary').toString('utf8');
  if (/text\/html/i.test(ct)) body = body.replace(/<br\s*\/?>/gi, '\n').replace(/<[^>]+>/g, '').replace(/&nbsp;/g, ' ');
  return { headers, body };
}

/** Mails the app sent through SES since `since` (LocalStack keeps them; nothing leaves the machine). Attached as evidence. */
export async function mails(since?: Date): Promise<Mail[]> {
  const res = await fetch(`${process.env.LOCALSTACK_URL ?? 'http://localhost:4566'}/_aws/ses`);
  const all = ((await res.json()).messages ?? []) as Record<string, any>[];
  const list = all
    // LocalStack timestamps have no zone and are UTC; with TZ=Asia/Tokyo a bare parse would shift them 9 h back
    .filter((m) => !since || new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(m.Timestamp) ? m.Timestamp : `${m.Timestamp}Z`) >= since)
    .map((m): Mail => {
      if (m.RawData) {
        const { headers, body } = parse(m.RawData);
        return { id: m.Id, from: headers.from ?? m.Source, to: headers.to ?? '', subject: headers.subject ?? '', body, timestamp: m.Timestamp };
      }
      return { id: m.Id, from: m.Source, to: (m.Destination?.ToAddresses ?? []).join(','), subject: m.Subject ?? '',
        body: `${m.Body?.text_part ?? ''}${m.Body?.html_part ?? ''}`, timestamp: m.Timestamp };
    });
  await test.info().attach('ses-mails', { body: JSON.stringify(list, null, 1), contentType: 'application/json' });
  return list;
}
