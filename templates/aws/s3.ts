import { S3Client, PutObjectCommand, GetObjectCommand, ListObjectsV2Command, DeleteObjectsCommand } from '@aws-sdk/client-s3';
import { test } from '@playwright/test';

// LocalStack only: HULFT (HULFT_STORAGE_TRANSPORT=s3), Folio and archive files live in these buckets.
const s3 = new S3Client({ region: process.env.AWS_REGION ?? 'ap-northeast-1', endpoint: process.env.AWS_ENDPOINT_URL_S3,
  credentials: { accessKeyId: 'test', secretAccessKey: 'test' } });

if (!/localhost|127\.0\.0\.1/.test(process.env.AWS_ENDPOINT_URL_S3 ?? '')) throw new Error('AWS_ENDPOINT_URL_S3 must point at LocalStack');

/** Place a batch input file (attached as evidence). */
export async function putFile(bucket: string, key: string, body: string | Buffer) {
  await s3.send(new PutObjectCommand({ Bucket: bucket, Key: key, Body: body }));
  await test.info().attach(`input s3://${bucket}/${key}`, { body: Buffer.from(body), contentType: 'text/plain' });
}

/** Read a batch output file (attached as evidence); null if absent. */
export async function getFile(bucket: string, key: string): Promise<string | null> {
  try {
    const o = await s3.send(new GetObjectCommand({ Bucket: bucket, Key: key }));
    const text = await o.Body!.transformToString();
    await test.info().attach(`output s3://${bucket}/${key}`, { body: text, contentType: 'text/plain' });
    return text;
  } catch (e) {
    if ((e as { name?: string }).name === 'NoSuchKey') return null;
    throw e;
  }
}

export async function listFiles(bucket: string, prefix = ''): Promise<string[]> {
  const r = await s3.send(new ListObjectsV2Command({ Bucket: bucket, Prefix: prefix }));
  return (r.Contents ?? []).map((c) => c.Key!);
}

/** Empty a bucket (prefix) before a case so outputs are unambiguous. */
export async function clearFiles(bucket: string, prefix = '') {
  const keys = await listFiles(bucket, prefix);
  if (keys.length) await s3.send(new DeleteObjectsCommand({ Bucket: bucket, Delete: { Objects: keys.map((Key) => ({ Key })) } }));
}
