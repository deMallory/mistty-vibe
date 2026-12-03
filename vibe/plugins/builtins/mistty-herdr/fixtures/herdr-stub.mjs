#!/usr/bin/env node
// Stub herdr binary for the shared fixtures: records each argv as one JSON
// line in HERDR_STUB_LOG, so both twins' fixture runners can compare what the
// hook asked herdr to do. Test support only.
import { appendFileSync } from 'node:fs';

appendFileSync(process.env.HERDR_STUB_LOG, `${JSON.stringify(process.argv.slice(2))}\n`);
