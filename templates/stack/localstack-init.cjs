// dev2-workflow: create what the app expects in LocalStack (LOCAL ONLY). Generic, driven by the app env:
//  - S3 buckets: every env var whose name contains BUCKET
//  - SES identities: every env var value that looks like an e-mail address and whose name has MAIL/EMAIL/FROM/RECEIVER
//  - Secrets Manager: qa/db/secrets.json  {"<secret name>": <string or JSON value>}  (written by setup for this project)
//  - SSM Parameter Store: qa/db/parameters.json  {"<full name>": <string or JSON value>}
// Run with NODE_PATH=<repo>/node_modules so the app's own AWS SDK is used; a client the app does not ship is skipped.
const fs = require('fs');
const path = require('path');
const sdk = (name) => { try { return require(`@aws-sdk/client-${name}`); } catch { return null; } };

(async () => {
  const region = process.env.AWS_REGION || 'ap-northeast-1';
  for (const k of ['AWS_ENDPOINT_URL', 'AWS_ENDPOINT_URL_S3']) {
    if (!/localhost|127\.0\.0\.1/.test(process.env[k] || '')) throw new Error(`${k} is not local`);
  }
  const s3 = sdk('s3');
  const buckets = new Set(Object.entries(process.env).filter(([k, v]) => /BUCKET/.test(k) && v && !/\s/.test(v)).map(([, v]) => v));
  if (s3) for (const Bucket of buckets) {
    await new s3.S3Client({ region }).send(new s3.CreateBucketCommand({ Bucket, CreateBucketConfiguration: { LocationConstraint: region } })).catch((e) => {
      if (!/BucketAlready/.test(e.name)) throw e;
    });
    console.log('bucket', Bucket);
  }
  const ses = sdk('ses');
  if (ses) {
    const client = new ses.SESClient({ region });
    const ids = new Set(Object.entries(process.env)
      .filter(([k, v]) => /(MAIL|EMAIL|FROM|RECEIVER)/.test(k) && /^[^@\s,]+@[^@\s,]+$/.test(v || '')).map(([, v]) => v));
    for (const EmailAddress of ids) await client.send(new ses.VerifyEmailIdentityCommand({ EmailAddress }));
    console.log(`ses identities verified: ${ids.size}`);
  }
  const secretsFile = path.join(__dirname, 'secrets.json');
  if (fs.existsSync(secretsFile)) {
    const sm = require('@aws-sdk/client-secrets-manager');
    const client = new sm.SecretsManagerClient({ region });
    for (const [Name, value] of Object.entries(JSON.parse(fs.readFileSync(secretsFile, 'utf8')))) {
      const SecretString = typeof value === 'string' ? value : JSON.stringify(value);
      await client.send(new sm.CreateSecretCommand({ Name, SecretString })).catch((e) => {
        if (!/ResourceExists/.test(e.name)) throw e;
        return client.send(new sm.PutSecretValueCommand({ SecretId: Name, SecretString }));
      });
      console.log('secret', Name);
    }
  }
  const paramsFile = path.join(__dirname, 'parameters.json');
  const ssm = sdk('ssm');
  if (ssm && fs.existsSync(paramsFile)) {
    const client = new ssm.SSMClient({ region });
    for (const [Name, value] of Object.entries(JSON.parse(fs.readFileSync(paramsFile, 'utf8')))) {
      if (Name.startsWith('_')) continue;  // "_note" keys document assumed values
      const Value = typeof value === 'string' ? value : JSON.stringify(value);
      await client.send(new ssm.PutParameterCommand({ Name, Value, Type: 'String', Overwrite: true }));
      console.log('parameter', Name);
    }
  }
})().catch((e) => { console.error(e); process.exit(1); });
