import type { APIRequestContext } from '@playwright/test';

/** wolfSessionKey from the dummy lambda (API_WOLF_SESSION_KEY). Locally any value works unless the API under test checks it. */
export async function wolfSessionKey(request: APIRequestContext): Promise<string> {
  const url = process.env.API_WOLF_SESSION_KEY;
  if (!url) throw new Error('API_WOLF_SESSION_KEY is not set: set the dummy lambda URL in the e2e env (workspace qa/e2e.env or tests/e2e-playwright/.env)');
  const res = await request.post(url, {
    headers: { 'Content-Type': 'text/xml; charset=UTF-8' },
    data: process.env.WOLF_SESSION_KEY_PARAM ?? '',
  });
  if (!res.ok()) throw new Error(`wolfSessionKey request failed: HTTP ${res.status()}`);
  const key = /<wolfSessionKey>([^<]+)<\/wolfSessionKey>/.exec(await res.text())?.[1];
  if (!key) throw new Error('wolfSessionKey not found in response');
  return key;
}

/** id80 = encrypt(inputString) via the BE GraphQL `encrypt` query (same call as PublicService_FE generateAuthParam). */
export async function encrypt(request: APIRequestContext, sessionKey: string, inputString: string): Promise<string> {
  const res = await request.post(process.env.API_URL_GRAPHQL!, {
    data: {
      query: `query($sessionKey: String!, $inputString: String!) {
        encrypt(input: { sessionKey: $sessionKey, inputString: $inputString }) { data statusCode }
      }`,
      variables: { sessionKey, inputString },
    },
  });
  const body = await res.json();
  const data = body?.data?.encrypt?.data;
  if (!data) throw new Error(`encrypt failed: ${JSON.stringify(body?.errors ?? body)}`);
  return data;
}

/** Standard invalid id80 values derived from a valid one (common-case checklist). */
export function id80Variants(valid: string) {
  const flip = valid.slice(0, -1) + (valid.at(-1) === 'A' ? 'B' : 'A');
  return { empty: '', short79: valid.slice(0, 79), long81: valid + 'A', tampered: flip };
}

/** App launch URL. Pass undefined to omit a param, '' to send it empty. */
export function launchUrl(path: string, id?: string, wolf?: string): string {
  const q = new URLSearchParams();
  if (id !== undefined) q.set('id', id);
  if (wolf !== undefined) q.set('wolfSessionKey', wolf);
  const s = q.toString();
  return s ? `${path}?${s}` : path;
}
