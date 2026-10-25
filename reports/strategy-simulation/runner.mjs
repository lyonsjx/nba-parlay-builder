import fs from 'node:fs';
import {simulateCase} from '../../strategy_policies.mjs';
const c=JSON.parse(fs.readFileSync(0,'utf8'));
globalThis.fetch=()=>{throw Error('Network forbidden during selection');};
process.stdout.write(JSON.stringify(simulateCase(c)));
